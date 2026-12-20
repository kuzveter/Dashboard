from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QPushButton, QVBoxLayout

from nexus.core.module_registry import MODULES


class NavigationPanel(QFrame):
    page_selected = Signal(str)

    def __init__(self, collapsed: bool = False):
        super().__init__()
        self.setObjectName("navPanel")
        self._collapsed = collapsed
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 8, 6, 8)
        self.toggle = QPushButton("☰")
        self.toggle.setToolTip("Свернуть / развернуть панель")
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self._collapsed))
        lay.addWidget(self.toggle)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for m in MODULES:
            b = QPushButton(m.title)
            b.setObjectName("navBtn")
            b.setCheckable(True)
            b.setToolTip(m.description)
            b.clicked.connect(lambda _=False, mid=m.id: self.page_selected.emit(mid))
            self.group.addButton(b)
            self.buttons[m.id] = b
            lay.addWidget(b)
        lay.addStretch(1)
        self.set_collapsed(collapsed)

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, value: bool) -> None:
        self._collapsed = value
        for mid, b in self.buttons.items():
            title = next(m.title for m in MODULES if m.id == mid)
            b.setText(title[:1] if value else title.replace("&", "&&"))
        self.setFixedWidth(52 if value else 210)

    def select(self, module_id: str) -> None:
        if module_id in self.buttons:
            self.buttons[module_id].setChecked(True)

    def set_order(self, order: list[str]) -> None:
        """Apply user-defined section order (spec 2.0 §4.3); unknown ids keep trailing default order."""
        if not order:
            return
        lay = self.layout()
        ordered = [mid for mid in order if mid in self.buttons] + [mid for mid in self.buttons if mid not in order]
        for i, mid in enumerate(ordered):
            lay.insertWidget(i + 1, self.buttons[mid])  # index 0 is the toggle button
