"""Extended command registry (plan Task 3): persistent favorites + command history in palette."""
from nexus.core.application import AppContext
from nexus.core.commands import (build_default_registry, get_favorites, is_favorite,
                                 log_command, recent_commands, toggle_favorite)
from nexus.ui.main_window import MainWindow

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


def test_toggle_favorite_persists(mini_ctx):
    assert get_favorites(mini_ctx) == []
    assert toggle_favorite(mini_ctx, "open:settings") is True
    assert is_favorite(mini_ctx, "open:settings")
    assert get_favorites(mini_ctx) == ["open:settings"]
    assert toggle_favorite(mini_ctx, "open:settings") is False   # повторный toggle убирает
    assert get_favorites(mini_ctx) == []


def test_recent_commands_order_and_limit(mini_ctx):
    log_command(mini_ctx, "palette", "open:settings", "DONE")
    log_command(mini_ctx, "palette", "open:notifications", "DONE")
    rec = recent_commands(mini_ctx, limit=10)
    assert len(rec) == 2
    assert rec[0]["command"] == "open:notifications"     # newest first
    assert rec[0]["status"] == "DONE"
    for i in range(15):
        log_command(mini_ctx, "palette", f"cmd:{i}", "DONE")
    assert len(recent_commands(mini_ctx, limit=5)) == 5


def test_get_favorites_non_list_config(mini_ctx):
    """Finding 8: ручная правка config.json строкой → [] (не список символов); не-строки отфильтровываются."""
    mini_ctx.config.set("fav_commands", "not-a-list")
    assert get_favorites(mini_ctx) == []
    mini_ctx.config.set("fav_commands", ["open:settings", 123, None])
    assert get_favorites(mini_ctx) == ["open:settings"]


def test_palette_favorites_on_top(window, mini_ctx, qtbot):
    toggle_favorite(mini_ctx, "theme_toggle")
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    assert p.current_command() is not None
    assert p.current_command().id == "theme_toggle"      # избранное первым


def test_palette_toggle_favorite_current(window, mini_ctx, qtbot):
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    p.select_command("open:settings")
    p.toggle_favorite_current()
    assert is_favorite(mini_ctx, "open:settings")


def test_palette_history_view(window, mini_ctx, qtbot):
    log_command(mini_ctx, "palette", "open:settings", "DONE")
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    p.toggle_history()
    assert p.list.count() >= 1
    assert "open:settings" in p.list.item(0).text()
    # история — только чтение: execute_current не выполняет команду и сообщает об этом
    before = window.current_page
    p.execute_current()
    assert "только чтение" in p.status_line.text()
    assert window.current_page == before
