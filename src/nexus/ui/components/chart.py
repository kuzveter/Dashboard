"""LineChart on pyqtgraph 0.14 (Release 3.0, plan Task 1). Public API unchanged:
LineChart(fixed_max=None, unit=""), .series dict, .set_series(dict).
Theme paints the widget background; the plot itself is transparent."""
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

PALETTE = ["#4f8cff", "#3ecf6e", "#f2c230", "#ef4444", "#a37bff", "#ff9f43", "#2ec4b6"]

pg.setConfigOptions(antialias=True)


class LineChart(QWidget):
    """Time series chart. series: name -> list of (t, value)."""

    def __init__(self, fixed_max: float | None = None, unit: str = ""):
        super().__init__()
        self.fixed_max, self.unit = fixed_max, unit
        self.series: dict[str, list[tuple[float, float]]] = {}
        self.setMinimumHeight(160)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._empty_label = QLabel("нет данных")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setObjectName("muted")
        lay.addWidget(self._empty_label)
        self._pw = pg.PlotWidget(background=None)
        self._plot_box = self._pw.plotItem
        self._plot_box.showGrid(x=False, y=True, alpha=0.2)
        self._plot_box.addLegend(offset=(8, 2))
        self._plot_items: list = []
        lay.addWidget(self._pw)
        self._apply_scale()

    def _apply_scale(self) -> None:
        pts_all = [pt for s in self.series.values() for pt in s]
        vmax = self.fixed_max or (max((v for _, v in pts_all), default=0.0) * 1.1)
        if vmax > 0:
            self._plot_box.setYRange(0, vmax, padding=0)
        axis = self._plot_box.getAxis("left")
        axis.setLabel(unit=self.unit) if self.unit else axis.setLabel()

    def set_series(self, series: dict) -> None:
        self.series = series
        has = any(len(pts) >= 2 for pts in series.values())
        self._empty_label.setVisible(not has)
        self._pw.setVisible(has)
        self._plot_box.clear()
        self._plot_items = []
        if has:
            pts_all = [pt for s in series.values() for pt in s]
            t0, t1 = min(t for t, _ in pts_all), max(t for t, _ in pts_all)
            span = max(t1 - t0, 1e-9)
            vmax = self.fixed_max or max(max(v for _, v in pts_all), 1e-9) * 1.1
            for idx, (name, pts) in enumerate(series.items()):
                if len(pts) < 2:
                    continue
                item = self._plot_box.plot(
                    [t0 + (t - t0) / span for t, _ in pts],
                    [min(v, vmax) for _, v in pts],
                    name=name,
                    pen=pg.mkPen(PALETTE[idx % len(PALETTE)], width=2),
                )
                item.setDownsampling(auto=True)
                item.setClipToView(True)
                self._plot_items.append(item)
        self._apply_scale()
