"""LineChart on pyqtgraph: public API (set_series / fixed_max / unit) unchanged (plan Task 1)."""
from PySide6.QtCore import Qt


def test_linechart_renders_series_offscreen(qtbot):
    from nexus.ui.components.chart import LineChart
    c = LineChart(unit="%")
    c.set_series({"CPU": [(0, 10), (1, 20), (2, 15)], "RAM": [(0, 30), (1, 35), (2, 40)]})
    assert len(c._plot_items) == 2          # один PlotDataItem на серию
    assert c.series["CPU"][1] == (1, 20)


def test_linechart_empty_series_shows_message(qtbot):
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    c.set_series({})
    assert c._empty_label.isVisibleTo(c)    # «нет данных» вместо пустого графика


def test_linechart_transparent_background():
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    assert c._pw.backgroundBrush().style() == Qt.BrushStyle.NoBrush  # фон красит тема


def test_chart_x_axis_relative_seconds(qtbot):
    """ось X — относительные секунды (t - t0), а не нормализация в [t0, t0+1]."""
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    c.set_series({"cpu": [(100.0, 10.0), (130.0, 20.0)]})
    xs = c._plot_items[0].getData()[0]
    assert list(xs) == [0.0, 30.0]
