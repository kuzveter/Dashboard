from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

import logging

log = logging.getLogger("nexus.ui.pages")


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
        self._pending: dict[str, bool] = {}

    def on_show(self) -> None:
        pass

    # Release 3.0 (plan Task 2): heavy data loads leave the GUI thread; one pending task per section
    def _section_busy(self, key: str) -> bool:
        return bool(self._pending.get(key))

    def run_async(self, ctx, fn, on_result, on_error=None, key: str = "default") -> None:
        """Run fn on ctx.workers; on_result/on_error run on the GUI thread. A second
        run_async for the same section is skipped while the first is still pending."""
        if self._section_busy(key):
            return
        self._pending[key] = True

        def done(res):
            self._pending[key] = False
            on_result(res)

        def failed(err):
            self._pending[key] = False
            if on_error:
                on_error(err)
            else:
                log.warning("async section %s failed: %s", key, err)

        ctx.workers.submit(fn, done, failed)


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
