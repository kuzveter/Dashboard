from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit

from nexus.modules.application_hub.discovery import default_sources
from nexus.ui.components.common import button_row, error, fill_table, info, make_table, safe_call, selected_data
from nexus.ui.pages.base import BasePage


class ApplicationHubPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Application Hub")
        self.ctx, self.st = ctx, ctx.apps
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Поиск…"); self.search.textChanged.connect(self.reload)
        self.cat = QComboBox(); self.cat.currentIndexChanged.connect(self.reload)
        self.sort = QComboBox(); self.sort.addItems(["name", "launches", "last", "category"]); self.sort.currentTextChanged.connect(self.reload)
        self.fav = QCheckBox("Избранное"); self.fav.toggled.connect(self.reload)
        for w in (self.search, self.cat, self.sort, self.fav): row.addWidget(w)
        self.layout_.addLayout(row)
        self.table = make_table(["Название", "Категория", "Группа", "★", "Запусков", "Последний запуск", "Источник", "Путь", "Состояние"])
        self.layout_.addWidget(self.table, 1)
        self.status = QLabel(""); self.status.setObjectName("muted"); self.layout_.addWidget(self.status)
        self.layout_.addLayout(button_row(("Сканировать", self.scan), ("Запустить", self.launch), ("Расположение", self.reveal), ("Избранное", self.toggle_fav),
                                          ("Категория…", self.set_cat), ("Новая категория…", self.new_cat), ("Группа…", self.set_group), ("Свойства", self.props)))
        self._fill_cats()
        self.reload()

    def _fill_cats(self):
        self.cat.blockSignals(True); self.cat.clear(); self.cat.addItem("Все категории", None)
        for c in self.st.categories(): self.cat.addItem(c["name"], c["id"])
        self.cat.blockSignals(False)

    def reload(self, *_):
        rows = self.st.list(self.search.text(), self.cat.currentData(), self.fav.isChecked(), None, self.sort.currentText())
        data = [[r["name"], r["category"] or "—", r["grp"] or "—", "★" if r["favorite"] else "", r["launches"], r["last_used"] or "—", r["source"], r["path"] or "—",
                 "доступно" if r["available"] else "НЕДОСТУПНО"] for r in rows]
        fill_table(self.table, data, user_data=[r["id"] for r in rows])
        self.status.setText(f"Записей: {len(rows)}")

    def scan(self):
        self.status.setText("Сканирование…")
        extra = self.ctx.config.get("app_dirs") or []
        self.ctx.workers.submit(lambda: self.st.sync(default_sources(extra)),
                                lambda r: (self.status.setText(f"Найдено {r['found']}, новых {r['added']}, недоступно {r['marked_unavailable']}"), self.reload()),
                                lambda e: (self.status.setText(f"Ошибка сканирования: {e}"), self.ctx.bus.publish("app_error", e)))

    def _id(self):
        i = selected_data(self.table)
        if i is None: info(self, "Application Hub", "Выберите программу.")
        return i

    def launch(self):
        i = self._id()
        if i: safe_call(self, self.st.launch, i); self.reload()

    def reveal(self):
        i = self._id()
        if i: safe_call(self, self.st.reveal, i)

    def toggle_fav(self):
        i = self._id()
        if i:
            cur = next(r for r in self.st.list() if r["id"] == i)["favorite"]
            self.st.set_favorite(i, not cur); self.reload()

    def set_cat(self):
        i = self._id()
        if not i: return
        names = [c["name"] for c in self.st.categories()]
        n, ok = QInputDialog.getItem(self, "Категория", "Выберите:", names, 0, False)
        if ok: self.st.set_category(i, next(c["id"] for c in self.st.categories() if c["name"] == n)); self.reload()

    def new_cat(self):
        n, ok = QInputDialog.getText(self, "Новая категория", "Название:")
        if ok and n.strip(): self.st.add_category(n); self._fill_cats()

    def set_group(self):
        i = self._id()
        if not i: return
        n, ok = QInputDialog.getText(self, "Группа", "Название группы (пусто — убрать из группы):")
        if ok: self.st.set_group(i, self.st.add_group(n) if n.strip() else None); self.reload()

    def props(self):
        i = self._id()
        if i:
            r = next(x for x in self.st.list() if x["id"] == i)
            info(self, r["name"], "\n".join(f"{k}: {r[k]}" for k in ("name", "path", "source", "identifier", "category", "available", "launches", "last_used", "discovered_at")))

    def on_show(self): self.reload()
