import os
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from nexus.adapters import platform_utils as pu
from nexus.modules.file_commander import service as fc
from nexus.ui.components.common import button_row, confirm, error, fill_table, fmt_bytes, fmt_ts, info, make_table, safe_call, selected_data
from nexus.ui.pages.base import BasePage


class FileCommanderPage(BasePage):
    def __init__(self, ctx):
        super().__init__("File Commander")
        self.ctx = ctx
        self.cancel = None
        self.cwd = str(Path.home())
        self.tabs = QTabWidget(); self.layout_.addWidget(self.tabs, 1)
        # browser
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.quick = QComboBox(); self.quick.addItem("Быстрый доступ…", None)
        for t, p in fc.quick_access(): self.quick.addItem(t, p)
        self.quick.currentIndexChanged.connect(lambda: self.quick.currentData() and self.go(self.quick.currentData()))
        self.path = QLineEdit(); self.path.returnPressed.connect(lambda: self.go(self.path.text()))
        up = QPushButton("↑"); up.clicked.connect(lambda: self.go(str(Path(self.cwd).parent)))
        for x in (self.quick, up, self.path): row.addWidget(x)
        l.addLayout(row)
        self.table = make_table(["Имя", "Размер", "Изменён"])
        self.table.doubleClicked.connect(self.open_sel)
        l.addWidget(self.table, 1)
        l.addLayout(button_row(("Открыть", self.open_sel), ("В закладки", self.bookmark_sel), ("Расположение", self.reveal_sel),
                               ("Переименовать…", self.rename), ("Переместить…", self.move), ("Удалить…", self.delete)))
        self.tabs.addTab(w, "Обзор")
        # search
        w = QWidget(); l = QVBoxLayout(w)
        r1 = QHBoxLayout()
        self.s_root = QLineEdit(str(Path.home())); self.s_pat = QLineEdit(); self.s_pat.setPlaceholderText("Имя или маска (*.py)")
        self.s_ext = QLineEdit(); self.s_ext.setPlaceholderText("Расширения: py,txt")
        self.s_type = QComboBox(); self.s_type.addItem("Любой тип", None); [self.s_type.addItem(t, t) for t in fc.TYPES]
        for x in (self.s_root, self.s_pat, self.s_ext, self.s_type): r1.addWidget(x)
        l.addLayout(r1)
        r2 = QHBoxLayout()
        self.s_min = QSpinBox(); self.s_min.setRange(0, 10**9); self.s_min.setSuffix(" КБ мин")
        self.s_max = QSpinBox(); self.s_max.setRange(0, 10**9); self.s_max.setSpecialValueText("без макс."); self.s_max.setSuffix(" КБ макс")
        self.s_days = QSpinBox(); self.s_days.setRange(0, 36500); self.s_days.setSpecialValueText("любая дата"); self.s_days.setSuffix(" дн. назад")
        self.s_depth = QSpinBox(); self.s_depth.setRange(1, 50); self.s_depth.setValue(8); self.s_depth.setPrefix("глубина ")
        self.s_limit = QSpinBox(); self.s_limit.setRange(1, 100000); self.s_limit.setValue(1000); self.s_limit.setPrefix("лимит ")
        for x in (self.s_min, self.s_max, self.s_days, self.s_depth, self.s_limit): r2.addWidget(x)
        l.addLayout(r2)
        l.addLayout(button_row(("Искать", self.start_search), ("Стоп", self.stop_search)))
        self.results = make_table(["Имя", "Размер", "Изменён", "Путь"]); l.addWidget(self.results, 1)
        self.s_status = QLabel(""); self.s_status.setObjectName("muted"); l.addWidget(self.s_status)
        l.addLayout(button_row(("Расположение", lambda: self.reveal_res()), ("В закладки", lambda: self.bookmark_res())))
        self._found = []
        self.tabs.addTab(w, "Поиск")
        # bookmarks
        w = QWidget(); l = QVBoxLayout(w)
        self.bm = make_table(["Название", "Группа", "Путь"]); l.addWidget(self.bm, 1)
        l.addLayout(button_row(("Добавить папку…", self.bm_add), ("Удалить", self.bm_del), ("Вверх", lambda: self.bm_move(-1)), ("Вниз", lambda: self.bm_move(1)),
                               ("Группа…", self.bm_group), ("Открыть", self.bm_open), ("Расположение", self.bm_reveal)))
        self.tabs.addTab(w, "Закладки")
        self.go(self.cwd); self.reload_bm()

    # browser
    def go(self, path):
        try:
            rows = fc.list_dir(path)
        except OSError as e:
            return error(self, f"Нет доступа: {e}")
        self.cwd = str(Path(path)); self.path.setText(self.cwd)
        fill_table(self.table, [[("📁 " if r["dir"] else "") + r["name"], "" if r["dir"] else fmt_bytes(r["size"]), fmt_ts(r["modified"])] for r in rows],
                   [[None, r["size"] or 0, r["modified"]] for r in rows], [r["path"] for r in rows])

    def _sel(self, table=None):
        p = selected_data(table or self.table)
        if not p: info(self, "File Commander", "Выберите объект.")
        return p

    def open_sel(self):
        p = self._sel()
        if p: self.go(p) if os.path.isdir(p) else safe_call(self, pu.open_path, p)

    def reveal_sel(self):
        p = self._sel()
        if p: safe_call(self, pu.reveal, p)

    def bookmark_sel(self):
        p = self._sel()
        if p: self.ctx.bookmarks.add(p); self.reload_bm()

    def _confirm_plan(self, pl: fc.Plan) -> bool:
        listing = "\n".join(pl.items[:15]) + (f"\n… и ещё {len(pl.items) - 15}" if len(pl.items) > 15 else "")
        return confirm(self, "Подтверждение", f"Операция: {pl.action}\nОбъектов: {len(pl.items)}, файлов внутри: {pl.total_files}, размер {fmt_bytes(pl.total_bytes)}\n"
                                              f"{('Куда: ' + pl.target) if pl.target else ''}\n\n{listing}")

    def _run(self, action, **kw):
        p = self._sel()
        if not p: return
        try:
            pl = fc.plan(action, [p], **kw)
        except fc.FileOpError as e:
            return error(self, str(e))
        if self._confirm_plan(pl):
            res = safe_call(self, fc.execute, pl, True)
            self.ctx.db.log_activity(f"file {action} {p}", f"ok {res}", "file_commander")
            self.go(self.cwd)

    def rename(self):
        n, ok = QInputDialog.getText(self, "Переименовать", "Новое имя:")
        if ok and n.strip(): self._run("rename", new_name=n.strip())

    def move(self):
        d = QFileDialog.getExistingDirectory(self, "Куда переместить")
        if d: self._run("move", target=d)

    def delete(self): self._run("delete")

    # search
    def start_search(self):
        self.stop_search()
        q = fc.SearchQuery(self.s_root.text(), self.s_pat.text().strip(), tuple(x.strip() for x in self.s_ext.text().split(",") if x.strip()), self.s_type.currentData(),
                           self.s_min.value() * 1024 or None, self.s_max.value() * 1024 or None,
                           (datetime.now().timestamp() - self.s_days.value() * 86400) if self.s_days.value() else None, None, self.s_depth.value(), self.s_limit.value())
        if not os.path.isdir(q.root): return error(self, "Корневая папка не существует.")
        self._found = []; fill_table(self.results, []); self.s_status.setText("Поиск…")
        self.cancel = self.ctx.workers.stream(lambda c: fc.search(q, c), self._batch, lambda _: self.s_status.setText(f"Готово. Найдено: {len(self._found)}"),
                                              lambda e: self.s_status.setText(f"Ошибка: {e}"))

    def _batch(self, items):
        self._found += items
        fill_table(self.results, [[r["name"], fmt_bytes(r["size"]), fmt_ts(r["modified"]), r["path"]] for r in self._found],
                   [[None, r["size"] or 0, r["modified"], None] for r in self._found], [r["path"] for r in self._found])
        self.s_status.setText(f"Найдено: {len(self._found)}…")

    def stop_search(self):
        if self.cancel: self.cancel.set()

    def reveal_res(self):
        p = self._sel(self.results)
        if p: safe_call(self, pu.reveal, p)

    def bookmark_res(self):
        p = self._sel(self.results)
        if p: self.ctx.bookmarks.add(os.path.dirname(p)); self.reload_bm()

    # bookmarks
    def reload_bm(self):
        rows = self.ctx.bookmarks.list()
        fill_table(self.bm, [[r["title"], r["grp"] or "—", r["path"] + ("" if os.path.exists(r["path"]) else "  (недоступно)")] for r in rows], user_data=[r["id"] for r in rows])
        self._bm = {r["id"]: r for r in rows}

    def bm_add(self):
        d = QFileDialog.getExistingDirectory(self, "Закладка")
        if d: self.ctx.bookmarks.add(d); self.reload_bm()

    def bm_del(self):
        i = self._sel(self.bm)
        if i: self.ctx.bookmarks.remove(i); self.reload_bm()

    def bm_move(self, d):
        i = self._sel(self.bm)
        if i:
            self.ctx.bookmarks.move(i, d); self.reload_bm()

    def bm_group(self):
        i = self._sel(self.bm)
        if i:
            n, ok = QInputDialog.getText(self, "Группа", "Название (пусто — без группы):")
            if ok: self.ctx.bookmarks.set_group(i, self.ctx.bookmarks.add_group(n.strip()) if n.strip() else None); self.reload_bm()

    def bm_open(self):
        i = self._sel(self.bm)
        if i and os.path.isdir(self._bm[i]["path"]): self.go(self._bm[i]["path"]); self.tabs.setCurrentIndex(0)
        elif i: error(self, "Папка недоступна.")

    def bm_reveal(self):
        i = self._sel(self.bm)
        if i: safe_call(self, pu.reveal, self._bm[i]["path"])

    def on_show(self): self.reload_bm()
