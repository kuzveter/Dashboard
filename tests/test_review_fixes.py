"""Review-fix pass (final review findings 1, 2, 4): PermissionGate on launch,
search action branch, router phrase matching."""
from nexus.core.application import AppContext
from nexus.core.control import CommandRouter
from nexus.ui.main_window import MainWindow

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    yield w
    try:
        w.close()          # closeEvent: timer.stop + ctx.shutdown; WA_DeleteOnClose возвращает дерево окна
    except RuntimeError:
        pass
    mini_ctx.shutdown()    # идемпотентная страховка


def test_launch_action_goes_through_permission_gate(window, mini_ctx, monkeypatch):
    launched = []
    monkeypatch.setattr(mini_ctx.apps, "launch", lambda aid: launched.append(aid))
    window.run_search_action({"action": ("launch_app", 7)})
    assert launched == [7]
    rows = mini_ctx.db.query("SELECT action, result FROM activity_log WHERE action LIKE 'permission:EXECUTE_APPLICATION%'")
    assert rows and "granted" in rows[0]["result"]


def test_search_action_shows_results(window, mini_ctx, monkeypatch):
    shown = []
    monkeypatch.setattr("nexus.ui.main_window.global_search",
                        lambda ctx, q, limit=40: [{"category": "T", "title": "x", "detail": "", "action": ("page", "settings")}])
    window.search_popup.show_results = lambda res: shown.append(res)
    window.run_search_action({"action": ("search", "python")})
    assert shown and shown[0][0]["title"] == "x"


def test_search_action_no_results_is_honest(window, mini_ctx, monkeypatch):
    monkeypatch.setattr("nexus.ui.main_window.global_search", lambda ctx, q, limit=40: [])
    window.run_search_action({"action": ("search", "zzz")})
    assert "не найдено" in window.status.text().lower() or "Ничего" in window.status.text()


def test_router_phrase_not_hijacked_by_short_alias(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("открой центр уведомлений")
    assert r["action"] == ("page", "notifications")
    r2 = CommandRouter(mini_ctx, None).route("открой автоматизации")
    assert r2["action"] == ("page", "automation_center")


def test_router_alias_matching_still_works(mini_ctx):
    assert CommandRouter(mini_ctx, None).route("открой мониторинг")["action"] == ("page", "system_monitor")
    assert CommandRouter(mini_ctx, None).route("открой железо")["action"] == ("page", "hardware_center")
    assert CommandRouter(mini_ctx, None).route("открой ии")["action"] == ("page", "ai_center")
    assert CommandRouter(mini_ctx, None).route("открой настройки")["action"] == ("page", "settings")
