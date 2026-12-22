"""NEXUS MEMORY page — knowledge list, notes, tags, links, history; indexing tab (plan Tasks 4–5)."""
import json
import os

from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPlainTextEdit, QPushButton, QSplitter, QTabWidget,
                               QTableWidget, QVBoxLayout, QWidget)

from nexus.modules.nexus_memory.indexer import FileIndexer
from nexus.modules.nexus_memory.store import KINDS, KnowledgeStore
from nexus.modules.nexus_memory.sync import sync_references
from nexus.ui.components.common import button_row, confirm, fill_table, info, make_table, selected_data
from nexus.ui.pages.base import BasePage

KIND_LABELS = {"note": "Заметка", "app": "Программа", "project": "Проект", "ai_model": "AI-модель",
               "error": "Ошибка", "fix": "Исправление", "indexed_file": "Файл"}


class NexusMemoryPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Nexus Memory")
        self.ctx = ctx
        self.store = KnowledgeStore(ctx.db)
        self.fileindex = FileIndexer(ctx.db)
        self._current_id: int | None = None
        self._scan_cancel = None
        self.tabs = QTabWidget()
        self.layout_.addWidget(self.tabs, 1)
        self._build_knowledge_tab()
        self._build_index_tab()

    # ================= Знания =================
    def _build_knowledge_tab(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Поиск по базе знаний…")
        self.search.returnPressed.connect(self.refresh_items)
        self.kind_filter = QComboBox(); self.kind_filter.addItem("Все типы", "")
        for k in KINDS:
            self.kind_filter.addItem(KIND_LABELS.get(k, k), k)
        self.kind_filter.currentIndexChanged.connect(lambda *_: self.refresh_items())
        row.addWidget(self.search, 1); row.addWidget(self.kind_filter)
        l.addLayout(row)
        split = QSplitter()
        self.items_t = make_table(["Тип", "Название", "Теги", "Обновлено"])
        split.addWidget(self.items_t)
        detail = QWidget(); dl = QVBoxLayout(detail)
        self.detail_title = QLabel("Выберите запись")
        self.detail_title.setObjectName("h2")
        self.detail_title.setWordWrap(True)
        dl.addWidget(self.detail_title)
        self.tags_edit = QLineEdit(); self.tags_edit.setPlaceholderText("Теги через запятую")
        dl.addWidget(self.tags_edit)
        self.note_edit = QPlainTextEdit(); self.note_edit.setPlaceholderText("Заметка…")
        dl.addWidget(self.note_edit, 1)
        dl.addWidget(QPushButton("Сохранить заметку и теги", clicked=self.save_detail))
        self.links_l = QLabel("Связи: —"); self.links_l.setWordWrap(True); dl.addWidget(self.links_l)
        self.history_l = QListWidget(); dl.addWidget(self.history_l, 1)
        split.addWidget(detail)
        split.setSizes([420, 380])
        l.addWidget(split, 1)
        l.addLayout(button_row(("Добавить заметку…", self.add_note), ("Связать с выбранным…", self.link_selected),
                               ("Открыть путь", self.open_path), ("Удалить", self.delete_selected)))
        self.stats_l = QLabel("База: —")
        self.stats_l.setObjectName("muted")
        l.addWidget(self.stats_l)
        self.tabs.addTab(w, "Знания")
        self.items_t.itemSelectionChanged.connect(self._show_detail)

    def on_show(self):
        self.run_async(self.ctx, lambda: sync_references(self.store, self.ctx.apps, self.ctx.projects, self.ctx.ai),
                       lambda _res: self.refresh_items(), key="sync")
        self.refresh_items()

    def refresh_items(self):
        q = self.search.text().strip()
        kind = self.kind_filter.currentData() or ""
        items = self.store.items(search=q, kind=kind)
        rows = [[KIND_LABELS.get(r["kind"], r["kind"]), r["title"],
                 ", ".join(sorted(t for t in (r["tags"] or "").split(", ") if t)), r["updated_at"]] for r in items]
        fill_table(self.items_t, rows, user_data=[r["id"] for r in items])
        counts = self.store.counts()
        self.stats_l.setText("База: " + ("; ".join(f"{KIND_LABELS.get(k, k)} — {n}" for k, n in sorted(counts.items())) or "пусто"))

    def _show_detail(self):
        iid = selected_data(self.items_t)
        if iid is None:
            return
        self._current_id = iid
        it = self.store.item(iid)
        if it is None:
            return
        self.detail_title.setText(f"{KIND_LABELS.get(it['kind'], it['kind'])}: {it['title']}" + (f"\n{it['detail']}" if it["detail"] else ""))
        self.tags_edit.setText(", ".join(it["tags"]))
        self.note_edit.setPlainText(it["note"] or "")
        self.links_l.setText("Связи: " + ("; ".join(l["to_title"] for l in it["links"]) or "—"))
        self.history_l.clear()
        for ch in it["changes"]:
            self.history_l.addItem(f"{ch['ts']} — {ch['what']}")

    def add_note(self):
        from PySide6.QtWidgets import QInputDialog
        title, ok = QInputDialog.getText(self, "Новая заметка", "Название заметки:")
        if not ok or not title:
            return
        iid = self.store.add_item("note", title)
        self.refresh_items()
        self._select(iid)

    def _select(self, iid: int):
        from PySide6.QtCore import Qt as _Qt
        for row in range(self.items_t.rowCount()):
            it = self.items_t.item(row, 0)
            if it is not None and it.data(_Qt.UserRole) == iid:
                self.items_t.selectRow(row)
                self._show_detail()
                return

    def save_detail(self):
        if self._current_id is None:
            return info(self, "Nexus Memory", "Выберите запись в таблице.")
        self.store.update_item(self._current_id, note=self.note_edit.toPlainText())
        self.store.set_tags(self._current_id, [t.strip() for t in self.tags_edit.text().split(",") if t.strip()])
        self.refresh_items()
        self._show_detail()

    def link_selected(self):
        a = selected_data(self.items_t)
        b = self._current_id
        if a is None or b is None or a == b:
            return info(self, "Связь", "Выберите запись в таблице и запись в деталях (разные).")
        self.store.link(b, a)
        self._show_detail()

    def delete_selected(self):
        iid = selected_data(self.items_t)
        if iid is None:
            return info(self, "Nexus Memory", "Выберите запись.")
        it = self.store.item(iid)
        if it and it["source"] == "auto" and not confirm(self, "Удаление", f"«{it['title']}» создана автоматически и вернётся при синке. Удалить?"):
            return
        self.store.delete_item(iid)
        self._current_id = None
        self.refresh_items()

    def open_path(self):
        iid = selected_data(self.items_t)
        if iid is None:
            return
        it = self.store.item(iid)
        if it and it.get("path") and os.path.exists(it["path"]):
            from nexus.adapters import platform_utils as pu
            pu.open_path(it["path"])

    # ================= Индексация =================
    def _build_index_tab(self):
        w = QWidget(); l = QVBoxLayout(w)
        self.loc_t = make_table(["Каталог", "Вкл", "Файлов", "Скан"])
        l.addWidget(self.loc_t, 1)
        l.addLayout(button_row(("Добавить каталог…", self.add_location_ui), ("Включить/Отключить", self.toggle_location),
                               ("Удалить", self.remove_location), ("Пересканировать", self.rescan),
                               ("Искать в файлах…", self.search_files_ui), ("Отменить скан", self.cancel_scan)))
        self.index_status = QLabel("Индекс: —")
        self.index_status.setObjectName("muted")
        l.addWidget(self.index_status)
        l.addLayout(button_row(("Экспорт JSON…", self.export_ui), ("Очистить базу знаний…", self.clear_ui)))
        self.tabs.addTab(w, "Индексация")

    def refresh_locations(self):
        locs = self.fileindex.locations()
        fill_table(self.loc_t, [[x["path"], "да" if x["enabled"] else "нет", str(x["files"] or 0), x["indexed_at"] or "—"] for x in locs],
                   user_data=[x["id"] for x in locs])
        stats = self.fileindex.indexed_stats()
        self.index_status.setText(f"Индекс: {stats['locations']} катал., {stats['files']} файлов")

    def add_location_ui(self, path: str | None = None):
        if path is None:
            path = QFileDialog.getExistingDirectory(self, "Каталог для индексации")
        if not path:
            return
        try:
            self.fileindex.add_location(path)
        except ValueError as e:
            return info(self, "Индексация", str(e))
        self.ctx.db.log_activity("knowledge add location", path, "nexus_memory")
        self.refresh_locations()

    def _selected_location(self):
        return selected_data(self.loc_t)

    def toggle_location(self):
        lid = self._selected_location()
        if lid is None:
            return info(self, "Индексация", "Выберите каталог.")
        loc = next((x for x in self.fileindex.locations() if x["id"] == lid), None)
        self.fileindex.set_enabled(lid, not (loc or {}).get("enabled", False))
        self.refresh_locations()

    def remove_location(self):
        lid = self._selected_location()
        if lid is None:
            return info(self, "Индексация", "Выберите каталог.")
        if confirm(self, "Удаление индекса", "Удалить каталог и его индекс из базы знаний?"):
            self.fileindex.remove_location(lid)
            self.refresh_locations()

    def rescan(self):
        lid = self._selected_location()
        if lid is None:
            return info(self, "Индексация", "Выберите каталог.")
        if self._scan_cancel is not None and not self._scan_cancel.is_set():
            self.index_status.setText("Скан уже выполняется — отмените его или дождитесь завершения")
            return
        if self._scan_cancel is not None:
            self._scan_cancel.set()
        self._last_scan: dict = {}
        self._scan_cancel = self.ctx.workers.stream(
            lambda cancel: self._scan_gen(lid, cancel),
            on_batch=self._scan_batch,
            on_done=self._scan_done,
            on_error=lambda e: self.index_status.setText(f"Ошибка скана: {e}"),
            batch=1)

    def _scan_gen(self, lid, cancel):
        # один вызов = один полный скан; stream нужен для cancel-able выполнения в пуле
        return [self.fileindex.scan(lid, cancel=cancel)]

    def _scan_batch(self, items):
        res = items[0]
        self._last_scan = res
        self.index_status.setText(f"Скан: {res['files']} файлов" + (" (прерван)" if res["cancelled"] else ""))

    def _scan_done(self, _res):
        # workers.stream доставляет в on_done возвращаемое значение run() (длину батча),
        # поэтому результат скана берём из _last_scan (заполнен в on_batch)
        res = self._last_scan or {"files": 0, "cancelled": False}
        self.refresh_locations()
        self.index_status.setText(f"Скан завершён: {res['files']} файлов" + (" (ПРЕРВАН)" if res["cancelled"] else ""))

    def cancel_scan(self):
        if self._scan_cancel is not None:
            self._scan_cancel.set()

    def hideEvent(self, event) -> None:      # уход со страницы останавливает скан (review fix 6)
        if self._scan_cancel is not None:
            self._scan_cancel.set()
        super().hideEvent(event)

    def search_files_ui(self):
        from PySide6.QtWidgets import QInputDialog
        q, ok = QInputDialog.getText(self, "Поиск в индексе", "Имя файла (подстрока):")
        if not ok or not q:
            return
        rows = self.fileindex.search_files(q)
        if not rows:
            return info(self, "Поиск в индексе", "Ничего не найдено.")
        fill_table(self.loc_t, [[r["path"], "файл", str(r["size_bytes"]), r["mtime"]] for r in rows])
        self.index_status.setText(f"Найдено файлов: {len(rows)} (показаны в таблице)")

    def export_ui(self, path: str | None = None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Экспорт базы знаний", "nexus_memory.json", "JSON (*.json)")
        if not path:
            return
        self.index_status.setText("Экспортирую…")
        def work():
            data = self.store.export_json()
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            return path
        self.run_async(self.ctx, work,
                       lambda p: self.index_status.setText(f"Экспортировано: {p}"),
                       lambda e: self.index_status.setText(f"Экспорт: {e}"), key="export")

    def clear_ui(self):
        if not confirm(self, "Очистка базы знаний", "Удалить все записи базы знаний (заметки, теги, связи)? Каталоги индексации останутся."):
            return
        n = self.store.clear()
        self.refresh_items()
        self.refresh_locations()
        self.index_status.setText(f"База знаний очищена, удалено записей: {n}")
