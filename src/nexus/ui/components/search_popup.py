"""Global search UI (spec 2.0 §21): debounced results popup with keyboard navigation."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem


class SearchPopup(QListWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self._results: list[dict] = []
        self.setWindowFlags(Qt.Popup)
        self.itemActivated.connect(self._go)
        self.itemClicked.connect(self._go)

    def show_results(self, results: list[dict]) -> None:
        self._results = results
        self.clear()
        if not results:
            self.hide()
            return
        for r in results:
            text = f"[{r['category']}] {r['title']}" + (f"  ·  {r['detail'][:70]}" if r["detail"] else "")
            QListWidgetItem(text, self)
        self.setCurrentRow(0)
        w = self.owner.search
        self.resize(max(360, w.width()), min(420, 8 + self.count() * max(24, self.sizeHintForRow(0))))
        self.move(w.mapToGlobal(QPoint(0, w.height())))
        self.show()

    def current_result(self):
        r = self.currentRow()
        return self._results[r] if 0 <= r < len(self._results) else None

    def _go(self, *_):
        res = self.current_result()
        self.hide()
        if res:
            self.owner.run_search_action(res)


class GlobalSearchBox(QLineEdit):
    def __init__(self, popup: SearchPopup):
        super().__init__()
        self.popup = popup

    def keyPressEvent(self, e) -> None:
        p = self.popup
        if p.isVisible():
            if e.key() == Qt.Key_Down:
                p.setCurrentRow(min(p.currentRow() + 1, p.count() - 1))
                return
            if e.key() == Qt.Key_Up:
                p.setCurrentRow(max(p.currentRow() - 1, 0))
                return
            if e.key() == Qt.Key_Escape:
                p.hide()
                return
        super().keyPressEvent(e)
