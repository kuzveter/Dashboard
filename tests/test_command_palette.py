"""Command Palette (Ctrl+K) over CommandRegistry (plan Task 5)."""
from nexus.core.application import AppContext
from nexus.core.commands import build_default_registry
from nexus.ui.main_window import MainWindow
from nexus.ui.components.command_palette import CommandPalette

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


@pytest.fixture
def window(mini_ctx):
    w = MainWindow(mini_ctx)
    yield w
    try:
        w.close()          # closeEvent: timer.stop + ctx.shutdown; WA_DeleteOnClose возвращает дерево окна
    except RuntimeError:
        pass
    mini_ctx.shutdown()    # идемпотентная страховка


def test_palette_lists_and_filters(window, mini_ctx, qtbot):
    p = CommandPalette(window, mini_ctx, build_default_registry(mini_ctx, window))
    qtbot.addWidget(p)
    p.open_()
    assert p.matches_count() >= 15
    p.filter_input.setText("монитор")
    assert p.matches_count() >= 1


def test_palette_executes_page_command(window, mini_ctx, qtbot):
    p = CommandPalette(window, mini_ctx, build_default_registry(mini_ctx, window))
    qtbot.addWidget(p)
    p.open_()
    p.filter_input.setText("open:system_monitor")
    p.select_command("open:system_monitor")
    p.execute_current()
    assert window.current_page == "system_monitor"
    row = mini_ctx.db.query("SELECT status FROM command_history WHERE source='palette'")
    assert row and row[0]["status"] == "DONE"


def test_palette_theme_toggle(window, mini_ctx, qtbot):
    p = CommandPalette(window, mini_ctx, build_default_registry(mini_ctx, window))
    qtbot.addWidget(p)
    before = mini_ctx.config.get("theme")
    p.open_()
    p.select_command("theme_toggle")
    p.execute_current()
    assert mini_ctx.config.get("theme") != before


def test_palette_router_fallback(window, mini_ctx, qtbot):
    from nexus.core.control import CommandRouter
    window.router = CommandRouter(mini_ctx, window)
    p = window.palette
    p.router = window.router
    mini_ctx.apps.list = lambda search="": [{"id": 3, "name": "Калькулятор", "path": ""}]
    qtbot.addWidget(p)
    p.open_()
    p.filter_input.setText("запусти калькулятор")
    assert p.has_router_fallback()                    # предложение «Выполнить: …»
    row = mini_ctx.db.query("SELECT command, status FROM command_history WHERE source='nexus_control'")
    p.execute_current()                       # execute_router теперь асинхронный (route() в пуле)
    qtbot.waitUntil(lambda: bool(mini_ctx.db.query(
        "SELECT command, status FROM command_history WHERE source='nexus_control'")), timeout=5000)
    assert window.current_page != ""                  # окно живо; действие не крэшило
    row2 = mini_ctx.db.query("SELECT command, status FROM command_history WHERE source='nexus_control'")
    assert row2 and row2[-1]["command"].startswith("запусти") and row2[-1]["status"] == "DONE"
