from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPlainTextEdit

from nexus.ui.components.common import button_row, confirm, error, fill_table, fmt_bytes, info, make_table, safe_call, selected_data
from nexus.ui.pages.base import BasePage


class ProjectStationPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Project Station")
        self.ctx, self.st = ctx, ctx.projects
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Поиск…"); self.search.textChanged.connect(self.reload)
        self.fav = QCheckBox("Избранное"); self.fav.toggled.connect(self.reload)
        row.addWidget(self.search); row.addWidget(self.fav)
        self.layout_.addLayout(row)
        self.table = make_table(["Название", "Тип", "Технологии", "Git", "Файлов", "Размер", "Изменён", "Состояние", "Путь"])
        self.table.itemSelectionChanged.connect(self.show_note)
        self.layout_.addWidget(self.table, 1)
        self.note = QPlainTextEdit(); self.note.setPlaceholderText("Заметка к проекту (сохраняется кнопкой «Сохранить заметку»)"); self.note.setMaximumHeight(70)
        self.layout_.addWidget(self.note)
        self.status = QLabel(""); self.status.setObjectName("muted"); self.layout_.addWidget(self.status)
        self.layout_.addLayout(button_row(("Корни сканирования…", self.set_roots), ("Сканировать", self.scan), ("Добавить вручную…", self.add_manual),
                                          ("Открыть папку", lambda: self.act("open_folder")), ("VS Code", lambda: self.act("open_vscode")),
                                          ("Терминал", lambda: self.act("open_terminal")), ("Git", lambda: self.act("open_git"))))
        self.layout_.addLayout(button_row(("Избранное", self.toggle_fav), ("Исключить из сканирования", self.exclude), ("Сохранить заметку", self.save_note),
                                          ("Удалить запись (файлы не трогаются)", self.remove)))
        self.cards = []
        self.reload()

    def reload(self, *_):
        self.cards = self.st.list(self.search.text(), self.fav.isChecked())
        rows, keys = [], []
        for c in self.cards:
            git = f"{c['git']['branch']} ({c['git']['dirty']} изм.)" if c["git"] else "—"
            tech = ", ".join(c["techs"]) + (f" (+{len(c['components'])} подпроект.)" if c["components"] else "")
            rows.append([("★ " if c["favorite"] else "") + c["name"], c["type"], tech, git, f"{c['files']}{'+' if c['approx'] else ''}", fmt_bytes(c["size"]),
                         c["last_modified"] or "—", c["state"], c["path"]])
            keys.append([None, None, None, None, c["files"], c["size"], None, None, None])
        fill_table(self.table, rows, keys, [c["id"] for c in self.cards])
        self.status.setText(f"Проектов: {len(self.cards)}. Корни: {', '.join(self.ctx.config.get('project_roots') or []) or 'не заданы'}")

    def _card(self):
        i = selected_data(self.table)
        if i is None: info(self, "Project Station", "Выберите проект."); return None
        return next((c for c in self.cards if c["id"] == i), None)

    def show_note(self):
        i = selected_data(self.table)
        c = next((c for c in self.cards if c["id"] == i), None)
        self.note.setPlainText((c or {}).get("note") or "")

    def set_roots(self):
        d = QFileDialog.getExistingDirectory(self, "Добавить корневой каталог для сканирования")
        if d:
            roots = list(self.ctx.config.get("project_roots") or [])
            if d not in roots: roots.append(d)
            self.ctx.config.set("project_roots", roots); self.reload()

    def scan(self):
        if not (self.ctx.config.get("project_roots") or []):
            return error(self, "Сначала добавьте корневой каталог.")
        self.status.setText("Сканирование…")
        self.ctx.workers.submit(self.st.refresh, lambda r: (self.status.setText(f"Обнаружено {r['detected']}, новых {r['added']}"), self.reload()),
                                lambda e: (self.status.setText(f"Ошибка: {e}"), self.ctx.bus.publish("app_error", e)))

    def add_manual(self):
        d = QFileDialog.getExistingDirectory(self, "Добавить проект")
        if d: safe_call(self, self.st.add_manual, d); self.reload()

    def act(self, name):
        c = self._card()
        if c:
            safe_call(self, getattr(self.st, name), c["path"])
            self.ctx.db.log_activity(f"{name} {c['name']}", "requested", "project_station")

    def toggle_fav(self):
        c = self._card()
        if c: self.st.set_favorite(c["id"], not c["favorite"]); self.reload()

    def exclude(self):
        c = self._card()
        if c and confirm(self, "Исключить", f"Исключить «{c['name']}» из каталога и будущих сканирований?"):
            self.st.set_excluded(c["id"], True); self.reload()

    def save_note(self):
        c = self._card()
        if c: self.st.set_note(c["id"], self.note.toPlainText()); self.reload()

    def remove(self):
        c = self._card()
        if c and confirm(self, "Удалить запись", f"Удалить «{c['name']}» из каталога? Файлы на диске останутся."):
            self.st.remove(c["id"]); self.reload()

    def on_show(self): self.reload()
