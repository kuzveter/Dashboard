from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QWidget)


def fmt_bytes(n) -> str:
    if n is None:
        return "—"
    n = float(n)
    for u in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or u == "ТБ":
            return f"{n:.0f} {u}" if u == "Б" else f"{n:.1f} {u}"
        n /= 1024


def fmt_pct(v) -> str:
    return "—" if v is None else f"{v:.0f}%"


def fmt_ts(t) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M") if t else "—"


def make_table(headers: list[str], select_rows: bool = True) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    if select_rows:
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setSectionsClickable(True)
    t._nx = {"rows": [], "keys": None, "data": None, "sort": None}
    t.horizontalHeader().sectionClicked.connect(lambda c, t=t: _on_header(t, c))
    return t


def _on_header(t, col):
    cur = t._nx["sort"]
    t._nx["sort"] = (col, not cur[1]) if cur and cur[0] == col else (col, True)
    _render(t)


def _render(t) -> None:
    st = t._nx
    idx = list(range(len(st["rows"])))
    if st["sort"]:
        col, asc = st["sort"]

        def key(i):
            k = st["keys"][i][col] if st["keys"] else None
            v = k if k is not None else str(st["rows"][i][col]).lower()
            return (0, v) if isinstance(v, (int, float)) else (1, v)
        try:
            idx.sort(key=key, reverse=not asc)
        except TypeError:
            pass
    t.setUpdatesEnabled(False)
    t.setRowCount(len(idx))
    for r, i in enumerate(idx):
        for j, v in enumerate(st["rows"][i]):
            it = QTableWidgetItem("" if v is None else str(v))
            if j == 0 and st["data"] is not None:
                it.setData(Qt.UserRole, st["data"][i])
            t.setItem(r, j, it)
    t.setUpdatesEnabled(True)


def fill_table(t: QTableWidget, rows: list[list], keys: list[list] | None = None, user_data: list | None = None) -> None:
    sel = selected_data(t)
    t._nx.update(rows=rows, keys=keys, data=user_data)
    _render(t)
    if sel is not None and user_data is not None:
        for r in range(t.rowCount()):
            if t.item(r, 0).data(Qt.UserRole) == sel:
                t.selectRow(r)
                break


def selected_data(t: QTableWidget):
    r = t.currentRow()
    if r < 0 or not t.item(r, 0):
        return None
    return t.item(r, 0).data(Qt.UserRole)


def confirm(parent, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


def info(parent, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def error(parent, text: str) -> None:
    QMessageBox.warning(parent, "NEXUS DESK", text)


def button_row(*buttons) -> QHBoxLayout:
    r = QHBoxLayout()
    for text, fn in buttons:
        b = QPushButton(text)
        b.clicked.connect(lambda _=False, f=fn: f())
        r.addWidget(b)
    r.addStretch(1)
    return r


def safe_call(parent, fn, *a, ok_msg: str | None = None):
    """Run a user action; show a clear message on failure instead of crashing."""
    try:
        res = fn(*a)
        if ok_msg:
            info(parent, "NEXUS DESK", ok_msg)
        return res
    except Exception as e:
        error(parent, f"{type(e).__name__}: {e}")
        return None
