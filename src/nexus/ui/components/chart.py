from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

PALETTE = ["#4f8cff", "#3ecf6e", "#f2c230", "#ef4444", "#a37bff", "#ff9f43", "#2ec4b6"]


class LineChart(QWidget):
    """Minimal QPainter chart (no extra dependency). series: name -> list of (t, value)."""

    def __init__(self, fixed_max: float | None = None, unit: str = ""):
        super().__init__()
        self.series: dict[str, list[tuple[float, float]]] = {}
        self.fixed_max, self.unit = fixed_max, unit
        self.setMinimumHeight(160)

    def set_series(self, series: dict) -> None:
        self.series = series
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, top, bottom = 48, 8, 18
        pw, ph = w - left - 8, h - top - bottom
        p.setPen(QPen(QColor(128, 128, 128, 60)))
        pts_all = [pt for s in self.series.values() for pt in s]
        if not pts_all:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignCenter, "нет данных")
            return
        vmax = self.fixed_max or max(max(v for _, v in pts_all), 1e-9) * 1.1
        t0, t1 = min(t for t, _ in pts_all), max(t for t, _ in pts_all)
        span = max(t1 - t0, 1e-9)
        for i in range(5):
            y = top + ph * i / 4
            p.drawLine(left, int(y), left + pw, int(y))
            p.setPen(QColor(150, 150, 150))
            p.drawText(2, int(y) + 4, f"{vmax * (1 - i / 4):.0f}{self.unit}")
            p.setPen(QPen(QColor(128, 128, 128, 60)))
        for idx, (name, pts) in enumerate(self.series.items()):
            if len(pts) < 2:
                continue
            col = QColor(PALETTE[idx % len(PALETTE)])
            p.setPen(QPen(col, 2))
            poly = QPolygonF([QPointF(left + (t - t0) / span * pw, top + ph * (1 - min(v, vmax) / vmax)) for t, v in pts])
            p.drawPolyline(poly)
            p.drawText(left + 6 + idx * 90, h - 4, "● " + name)
