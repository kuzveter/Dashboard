"""Storage Intelligence page (spec 3.0 §6.1; plan increment 3 Task 3) — read-only:
overview, large files, duplicates. No file deletion anywhere."""
import os
import threading

from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QTabWidget, QTableWidget, QVBoxLayout, QWidget)

from nexus.modules.storage_intelligence.service import Scanner
from nexus.ui.components.common import button_row, fill_table, make_table, selected_data
from nexus.ui.pages.base import BasePage


def _fmt_size(n: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return f"{n:.1f} {unit}" if unit != "Б" else f"{n} {unit}"
        n /= 1024
    return str(n)


class StoragePage(BasePage):
    def __init__(self, ctx):
        super().__init__("Storage Intelligence")
        self.ctx = ctx
        self.scanner = Scanner()
        self.tabs = QTabWidget()
        self.layout_.addWidget(self.tabs, 1)
        self._build_overview()
        self._build_large()
        self._build_duplicates()

    # ================= Обзор =================
    def _build_overview(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.dir_input = QLineEdit(); self.dir_input.setPlaceholderText("Каталог для анализа…")
        row.addWidget(self.dir_input, 1)
        row.addWidget(QPushButton("Обзор…", clicked=self._browse_overview))
        row.addWidget(QPushButton("Анализировать", clicked=self.refresh_overview))
        l.addLayout(row)
        self.overview_t = make_table(["Каталог", "Размер"])
        l.addWidget(self.overview_t, 1)
        self.overview_l = QLabel("Итог: —")
        self.overview_l.setObjectName("muted")
        l.addWidget(self.overview_l)
        self.growth_l = QLabel("Растущие каталоги: UNKNOWN — нужна история сканов (не собирается в этой версии).")
        self.growth_l.setObjectName("muted")
        self.growth_l.setWordWrap(True)
        l.addWidget(self.growth_l)
        self.tabs.addTab(w, "Обзор")

    def _browse_overview(self):
        d = QFileDialog.getExistingDirectory(self, "Каталог для анализа", self.dir_input.text() or "")
        if d:
            self.dir_input.setText(d)

    def refresh_overview(self):
        root = self.dir_input.text().strip()
        if not root:
            self.overview_l.setText("Итог: укажите каталог")
            return

        def done(res):
            skipped = res.pop("_skipped", [])
            cancelled = res.pop("_cancelled", False)
            total = sum(res.values())
            fill_table(self.overview_t, [[k, _fmt_size(v)] for k, v in res.items()])
            text = f"Сумма подкаталогов: {_fmt_size(total)} (файлы в корне не учтены) · содержимое не читается, только размеры."
            if skipped:
                text += f" Пропущено каталогов: {len(skipped)}."
            if cancelled:
                text += " · ПРЕРВАН"
            self.overview_l.setText(text)

        self.run_async(self.ctx, lambda: self.scanner.dir_sizes(root), done,
                       lambda e: self.overview_l.setText(f"Ошибка: {e}"), key="overview")

    # ================= Большие файлы =================
    def _build_large(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.large_dir = QLineEdit(); self.large_dir.setPlaceholderText("Каталог…")
        row.addWidget(self.large_dir, 1)
        row.addWidget(QPushButton("Обзор…", clicked=self._browse_large))
        self.large_min = QDoubleSpinBox(); self.large_min.setRange(0.001, 100000); self.large_min.setValue(100)
        self.large_min.setDecimals(3)
        self.large_min.setSuffix(" МБ")
        row.addWidget(QLabel("Минимум:")); row.addWidget(self.large_min)
        row.addWidget(QPushButton("Найти", clicked=self.refresh_large))
        l.addLayout(row)
        self.large_t = make_table(["Путь", "Размер", "Изменён"])
        l.addWidget(self.large_t, 1)
        l.addLayout(button_row(("Открыть расположение", self._open_selected),
                               ("Отменить", lambda: self._cancel_key("large"))))
        self.large_l = QLabel("Топ-50 по размеру. Чтение только метаданных.")
        self.large_l.setObjectName("muted")
        l.addWidget(self.large_l)
        self.tabs.addTab(w, "Большие файлы")

    def _browse_large(self):
        d = QFileDialog.getExistingDirectory(self, "Каталог", self.large_dir.text() or "")
        if d:
            self.large_dir.setText(d)

    def refresh_large(self):
        root = self.large_dir.text().strip()
        if not root:
            return
        if getattr(self, "_cancel_large", None) is not None and not self._cancel_large.is_set():
            self.large_l.setText("Поиск уже выполняется…")
            return
        self._cancel_large = threading.Event()
        cancel = self._cancel_large

        def done(rows):
            fill_table(self.large_t, [[r["path"], _fmt_size(r["size_bytes"]), r["mtime"]] for r in rows],
                       user_data=[r["path"] for r in rows])
            text = f"Найдено: {len(rows)} файлов ≥ {self.large_min.value():g} МБ"
            if cancel.is_set():
                text += " · ПРЕРВАН"
            self.large_l.setText(text)

        self.ctx.workers.stream(
            lambda c: [self.scanner.large_files(root, min_mb=self.large_min.value(), cancel=c)],
            on_batch=lambda items: done(items[0]),
            on_error=lambda e: self.large_l.setText(f"Ошибка: {e}"),
            batch=1)

    def _open_selected(self):
        t = self.overview_t if self.tabs.currentIndex() == 0 else self.large_t
        path = selected_data(t) or (self.dir_input.text().strip() if self.tabs.currentIndex() == 0 else self.large_dir.text().strip())
        if path and os.path.isdir(path):
            from nexus.adapters import platform_utils as pu
            pu.open_path(path)
        elif path and os.path.exists(path):
            from nexus.adapters import platform_utils as pu
            pu.open_path(os.path.dirname(path))

    # ================= Дубликаты =================
    def _build_duplicates(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.dup_dir = QLineEdit(); self.dup_dir.setPlaceholderText("Каталог для поиска дубликатов…")
        row.addWidget(self.dup_dir, 1)
        row.addWidget(QPushButton("Обзор…", clicked=self._browse_dup))
        row.addWidget(QPushButton("Найти дубликаты…", clicked=lambda: self.run_duplicates_ui()))
        row.addWidget(QPushButton("Отменить", clicked=lambda: self._cancel_key("dup")))
        l.addLayout(row)
        self.dup_t = make_table(["Группа", "Файлов", "Размер", "Путь"])
        l.addWidget(self.dup_t, 1)
        self.dup_status = QLabel("Дубликаты: запуск только по явному запросу; удаление не выполняется.")
        self.dup_status.setObjectName("muted")
        self.dup_status.setWordWrap(True)
        l.addWidget(self.dup_status)
        self.tabs.addTab(w, "Дубликаты")

    def _browse_dup(self):
        d = QFileDialog.getExistingDirectory(self, "Каталог для дубликатов", self.dup_dir.text() or "")
        if d:
            self.dup_dir.setText(d)

    def _cancel_key(self, key: str):
        if key == "dup":
            cancel = getattr(self, "_dup_cancel", None)
        else:
            cancel = getattr(self, f"_cancel_{key}", None)
        if cancel is not None:
            cancel.set()

    def run_duplicates_ui(self, root: str | None = None):
        if root is None:
            root = self.dup_dir.text().strip()
        if not root:
            self.dup_status.setText("Укажите каталог для поиска дубликатов.")
            return
        if getattr(self, "_dup_running", False):
            self.dup_status.setText("Поиск дубликатов уже выполняется — отмените его или дождитесь завершения.")
            return
        self._dup_running = True
        self._dup_cancel = threading.Event()
        self.ctx.workers.stream(
            lambda cancel: [self.scanner.find_duplicates(root, cancel=cancel,
                                                        on_progress=lambda n: self._dup_progress(n))],
            on_batch=self._dup_batch,
            on_done=self._dup_done,
            on_error=self._dup_error,
            batch=1)

    def _dup_error(self, e):
        self._dup_running = False
        self.dup_status.setText(f"Ошибка: {e}")

    def _dup_progress(self, n: int):
        # вызывается из рабочего потока — только лёгкое состояние, без виджетов
        self._dup_scanned = n

    def _dup_batch(self, items):
        res = items[0]
        self._last_dup = res
        self._dup_running = False
        rows = []
        for gi, group in enumerate(res["groups"], 1):
            for f in group:
                rows.append([str(gi), str(len(group)), _fmt_size(f["size_bytes"]), f["path"]])
        fill_table(self.dup_t, rows)
        status = (f"Найдено {len(res['groups'])} групп дубликатов · просканировано {res['scanned_files']} файлов · "
                  f"лишний объём {_fmt_size(res['wasted_bytes'])}")
        if res["cancelled"]:
            status += " · ПРЕРВАН"
        self.dup_status.setText(status)

    def _dup_done(self, _res):
        res = getattr(self, "_last_dup", None)
        if res is None:
            return
        self._dup_batch([res])               # финальное состояние после завершения стрима
