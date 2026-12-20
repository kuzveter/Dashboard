from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


def card() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


class BasePage(QWidget):
    def __init__(self, title: str):
        super().__init__()
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(20, 16, 20, 16)
        self.layout_.setSpacing(12)
        h = QLabel(title)
        h.setObjectName("h1")
        self.layout_.addWidget(h)

    def on_show(self) -> None:
        pass


class NotImplementedPage(BasePage):
    """Honest placeholder for a module not yet built; makes no data claims."""

    def __init__(self, info):
        super().__init__(info.title)
        c = card()
        cl = QVBoxLayout(c)
        cl.addWidget(QLabel(f"Модуль не реализован. Запланирован на STAGE {info.stage}."))
        d = QLabel(info.description)
        d.setObjectName("muted")
        cl.addWidget(d)
        self.layout_.addWidget(c)
        self.layout_.addStretch(1)
