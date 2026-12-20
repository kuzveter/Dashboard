from PySide6.QtWidgets import QLabel, QPlainTextEdit

from nexus.ui.components.common import button_row, fill_table, make_table, selected_data
from nexus.ui.pages.base import BasePage


class IntelligencePage(BasePage):
    def __init__(self, ctx):
        super().__init__("System Intelligence")
        self.ctx = ctx
        self.table = make_table(["Серьёзность", "Что обнаружено", "Когда", "Достоверность", "Тип вывода"]); self.layout_.addWidget(self.table, 1)
        self.table.itemSelectionChanged.connect(self.detail)
        self.text = QPlainTextEdit(); self.text.setReadOnly(True); self.text.setMaximumHeight(160); self.layout_.addWidget(self.text)
        self.note = QLabel("Правила не срабатывают на одном замере: CPU — 60 с, RAM — 5 мин, диски — 3 подтверждения, процессы — 4+ замера. Автоисправлений нет.")
        self.note.setObjectName("muted"); self.note.setWordWrap(True); self.layout_.addWidget(self.note)
        self.layout_.addLayout(button_row(("Сбросить список", self.reset),))
        self.items = []

    def reload(self):
        self.items = list(self.ctx.monitor.findings.values())
        fill_table(self.table, [[f.severity, f.title, f.detected_at, f.confidence, "факт" if f.kind == "fact" else "предположение"] for f in self.items], user_data=list(range(len(self.items))))

    def detail(self):
        i = selected_data(self.table)
        if i is None or i >= len(self.items): return
        f = self.items[i]
        self.text.setPlainText(f"Что обнаружено: {f.title}\nКогда: {f.detected_at}\nПодтверждающие показатели:\n  - " + "\n  - ".join(f.evidence) +
                               f"\nДостоверность: {f.confidence} ({'факт' if f.kind == 'fact' else 'предположение'})\nЧто проверить: {f.check}")

    def reset(self): self.ctx.monitor.findings.clear(); self.reload()
    def on_show(self): self.reload()
