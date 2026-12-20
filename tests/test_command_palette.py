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
    w.timer.stop()
    mini_ctx.shutdown()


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
