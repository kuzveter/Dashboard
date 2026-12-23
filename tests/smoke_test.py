"""GUI smoke test in Qt offscreen mode."""
import time

import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from nexus.core.application import AppContext
from nexus.core.module_registry import MODULES
from nexus.ui.main_window import MainWindow
from nexus.ui.pages.base import NotImplementedPage


@pytest.fixture
def win(tmp_path):
    app = QApplication.instance() or QApplication([])
    ctx = AppContext(base=tmp_path)
    ctx.config.set("close_to_tray", False)  # tests close windows for real
    w = MainWindow(ctx)
    w.show()
    yield w
    try:
        w.close()
    except RuntimeError:
        pass  # окно уже удалено (WA_DeleteOnClose;some tests close it inside the body)


def pump(n=3):
    import time
    for _ in range(n):
        QApplication.processEvents(); time.sleep(0.15)


def wait_for_sample(win, timeout=20.0):
    """Детерминированно ждём первый сэмпл монитора: первый тик собирает GPU/процессы/диски
    и может идти дольше фиксированного pump-окна (иначе тайминг-флактивность)."""
    import time
    deadline = time.monotonic() + timeout
    while win.ctx.monitor.latest is None and time.monotonic() < deadline:
        QApplication.processEvents(); time.sleep(0.1)
    return win.ctx.monitor.latest


def test_all_pages_navigable_and_built(win):
    for m in MODULES:
        win.show_page(m.id)
        assert win.stack.currentWidget() is win.pages[m.id]
        assert not isinstance(win.pages[m.id], NotImplementedPage), m.id
        pump(1)


def test_monitor_feeds_ui(win):
    s = wait_for_sample(win)
    assert s and s["cpu"] is not None and s["mem"]["total"] > 0
    win.show_page("system_monitor"); pump(3)
    assert "CPU:" in win.pages["system_monitor"].cpu_info.text()
    assert win.pages["system_monitor"].proc_table.rowCount() > 0
    win.show_page("command_center"); pump(2)
    assert "Загрузка" in win.pages["command_center"].labels["cpu"].text()
    assert win.health.text().startswith("Система:")


def test_command_center_layout_customization(win):
    cc = win.pages["command_center"]
    cfg = cc.layout_cfg(); cfg[1]["visible"] = False
    win.ctx.config.set("cc_layout", cfg); cc.rebuild()
    assert "cpu" not in cc.labels and "ram" in cc.labels
    win.ctx.config.set("cc_hidden_rows", ["ram.swap"]); win.show_page("command_center")
    wait_for_sample(win); pump(2)
    assert "Swap" not in cc.labels["ram"].text() and "Использовано" in cc.labels["ram"].text()
    win.ctx.config.set("cc_layout", None); cc.rebuild(); assert "cpu" in cc.labels


def test_charts_and_intervals(win):
    pump(4)
    p = win.pages["system_monitor"]; win.show_page("system_monitor")
    p.tabs.setCurrentIndex(1)
    for name in ("60 секунд", "15 минут", "1 час", "24 часа"):
        p.interval.setCurrentText(name); p.refresh_chart()
    p.interval.setCurrentText("60 секунд"); p.refresh_chart()
    assert any(len(v) > 1 for v in p.chart.series.values())


def test_theme_switch_and_persist(win):
    for t in ("MIDNIGHT", "LIGHT", "GRAPHITE"):
        win.ctx.config.set("theme", t); win.apply_theme()
    win.pages["settings"].theme.setCurrentText("LIGHT")
    assert win.ctx.config.get("theme") == "LIGHT"


def test_nav_collapse_and_state_saved(win, tmp_path):
    win.nav.set_collapsed(True); win.show_page("settings"); win.close()
    from nexus.core.config import Config
    c = Config(tmp_path / "config.json")
    assert c.get("nav_collapsed") is True and c.get("last_page") == "settings"


def test_search_navigates(win):
    win.search.setText("monitor"); win.search.returnPressed.emit()
    assert win.current_page == "system_monitor"


def test_notification_flow_updates_badge(win):
    win.ctx.notifier.add("warning", "Тест", "тело", "проверить")
    # badge refreshes on the next monitor sample (~1s); other sources (e.g. disk-full rule)
    # may legitimately add notifications too, so assert non-zero rather than exactly 1
    for _ in range(60):
        QApplication.processEvents()
        if win.bell.text() != "🔔 0":
            break
        time.sleep(0.1)
    assert win.bell.text() != "🔔 0"
    win.show_page("notifications"); assert win.pages["notifications"].table.rowCount() >= 1


def test_file_search_streams_in_ui(win, tmp_path):
    for i in range(120): (tmp_path / f"f{i}.txt").write_text("x")
    p = win.pages["file_commander"]; win.show_page("file_commander")
    p.s_root.setText(str(tmp_path)); p.s_pat.setText("*.txt"); p.start_search(); pump(6)
    assert len(p._found) == 120 and p.results.rowCount() == 120


def test_app_scan_and_project_scan_via_workers(win, tmp_path):
    (tmp_path / "proj").mkdir(); (tmp_path / "proj/package.json").write_text("{}")
    win.ctx.config.set("project_roots", [str(tmp_path)])
    p = win.pages["project_station"]; p.scan(); pump(6)
    assert p.table.rowCount() == 1
    win.pages["application_hub"].scan(); pump(6)


def test_shutdown_stops_threads(tmp_path):
    app = QApplication.instance() or QApplication([])
    ctx = AppContext(base=tmp_path); ctx.start_monitor(); pump(2)
    t = ctx.monitor._thread
    ctx.shutdown()
    assert not t.is_alive()


def test_page_failure_isolated(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    import nexus.ui.main_window as mw
    monkeypatch.setattr(mw, "AiCenterPage", lambda ctx: 1 / 0)
    w = mw.MainWindow(AppContext(base=tmp_path))
    assert isinstance(w.pages["ai_center"], NotImplementedPage) and not isinstance(w.pages["system_monitor"], NotImplementedPage)
    w.close()
