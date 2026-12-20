from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel

from nexus.modules.notifications.service import CATEGORIES
from nexus.ui.components.common import button_row, fill_table, make_table
from nexus.ui.pages.base import BasePage


class NotificationsPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Notifications")
        self.ctx = ctx
        row = QHBoxLayout()
        row.addWidget(QLabel("Показывать категории:"))
        muted = set(ctx.config.get("notifications_muted") or [])
        self.boxes = {}
        for k, v in CATEGORIES.items():
            cb = QCheckBox(v); cb.setChecked(k not in muted); cb.toggled.connect(self.save_mute); self.boxes[k] = cb; row.addWidget(cb)
        row.addStretch(1)
        self.layout_.addLayout(row)
        self.table = make_table(["Время", "Категория", "Заголовок", "Описание", "Действие"]); self.layout_.addWidget(self.table, 1)
        self.layout_.addLayout(button_row(("Отметить прочитанными", self.read), ("Очистить", self.clear)))

    def save_mute(self):
        self.ctx.config.set("notifications_muted", [k for k, c in self.boxes.items() if not c.isChecked()])

    def reload(self):
        rows = self.ctx.notifier.list()
        fill_table(self.table, [[r["ts"], CATEGORIES.get(r["category"], r["category"]), ("● " if not r["read"] else "") + r["title"], (r["body"] or "").replace("\n", " · "), r["action"] or "—"] for r in rows])

    def read(self): self.ctx.notifier.mark_all_read(); self.reload()
    def clear(self): self.ctx.notifier.clear(); self.reload()
    def on_show(self): self.reload()
