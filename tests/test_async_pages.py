"""Async on_show plumbing: BasePage.run_async busy-guard (plan Task 2)."""
import threading

from nexus.core.application import AppContext
from nexus.ui.pages.windows_control_page import WindowsControlPage

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


def test_run_async_delivers_result(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    got = []
    page.run_async(mini_ctx, lambda: [1, 2], lambda rows: got.append(rows), key="net")
    qtbot.waitUntil(lambda: got == [[1, 2]], timeout=3000)
    assert not page._section_busy("net")


def test_run_async_skips_when_section_busy(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    calls = []
    gate = threading.Event()
    page.run_async(mini_ctx, lambda: gate.wait(2) and "first", lambda r: calls.append(r), key="svc")
    assert page._section_busy("svc")
    page.run_async(mini_ctx, lambda: "second", lambda r: calls.append(r), key="svc")  # пропустится
    gate.set()
    qtbot.waitUntil(lambda: not page._section_busy("svc"), timeout=3000)
    assert calls == ["first"]


def test_run_async_reports_error(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    errs = []
    page.run_async(mini_ctx, lambda: 1 / 0, lambda r: None, on_error=lambda e: errs.append(e), key="x")
    qtbot.waitUntil(lambda: bool(errs), timeout=3000)
    assert "ZeroDivisionError" in errs[0]
    assert not page._section_busy("x")


def test_refresh_chart_loads_history_async(qtbot, mini_ctx, monkeypatch):
    import time as _time
    from nexus.ui.pages.system_monitor_page import SystemMonitorPage
    mini_ctx.start_monitor()
    qtbot.addWidget(SystemMonitorPage(mini_ctx))
    page = SystemMonitorPage(mini_ctx)
    mini_ctx.monitor.live = []
    slow_history = lambda metric, seconds, max_points=300: (
        _time.sleep(0.2), [(1.0, 5.0), (2.0, 7.0)])[-1]
    monkeypatch.setattr(mini_ctx.monitor.store, "history", slow_history)
    for cb in page.metric_boxes.values():
        cb.setChecked(False)
    page.metric_boxes["cpu"].setChecked(True)
    page.interval.setCurrentText("15 минут")   # ветка SQLite-истории, не live
    page.refresh_chart()
    assert page._section_busy("chart")               # чтение истории ушло в пул, GUI не ждал
    qtbot.waitUntil(lambda: not page._section_busy("chart"), timeout=3000)
    assert page.chart.series.get("CPU %") == [(1.0, 5.0), (2.0, 7.0)]
    mini_ctx.shutdown()


def test_chart_history_stale_discard_and_latest_reissue(qtbot, mini_ctx, monkeypatch):
    import time as _time
    from nexus.ui.pages.system_monitor_page import SystemMonitorPage
    mini_ctx.start_monitor()
    page = SystemMonitorPage(mini_ctx)
    slow_history = lambda metric, seconds, max_points=300: (
        _time.sleep(0.15), [(1.0, float(seconds))])[-1]
    monkeypatch.setattr(mini_ctx.monitor.store, "history", slow_history)
    for cb in page.metric_boxes.values():
        cb.setChecked(False)
    page.metric_boxes["cpu"].setChecked(True)

    page.interval.setCurrentText("15 минут")       # 900 — async load starts
    page.refresh_chart()
    page.interval.setCurrentText("1 час")          # 3600 — guard skips, request must be re-issued
    page.refresh_chart()
    # ждём сам перезапрошенный payload 3600, а не просто «not busy»: waitUntil(not busy)
    # может поймать зазор между завершением 900 и перезапросом 3600 (источник флаки-провалов)
    qtbot.waitUntil(lambda: page.chart.series.get("CPU %") == [(1.0, 3600.0)], timeout=3000)

    page.interval.setCurrentText("15 минут")
    page.refresh_chart()                           # pending 900
    page.interval.setCurrentText("60 секунд")      # live branch paints immediately
    page.refresh_chart()
    qtbot.waitUntil(lambda: not page._section_busy("chart"), timeout=3000)
    # устаревший payload 900 [(1.0, 900.0)] не должен перезаписать live-график.
    # Сравнение со снятым live-снимком флако: монитор продолжает добавлять замеры.
    assert page.chart.series.get("CPU %") != [(1.0, 900.0)]
    mini_ctx.shutdown()
