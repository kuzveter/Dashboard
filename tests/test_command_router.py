"""NEXUS CONTROL v1 — allowlist CommandRouter (plan Task 6). Route only forms actions;
execution happens once, through MainWindow.run_search_action."""
from types import SimpleNamespace

from nexus.core.application import AppContext
from nexus.core.control import CommandRouter

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


def test_router_opens_page(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("открой мониторинг")
    assert r["status"] == "DONE" and r["action"] == ("page", "system_monitor")


def test_router_opens_russian_alias(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("открой железо")
    assert r["status"] == "DONE" and r["action"] == ("page", "hardware_center")


def test_router_cpu_report_unavailable_without_monitor(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("покажи загрузку CPU")
    assert r["status"] == "UNAVAILABLE"        # честный статус, не выдуманные цифры


def test_router_cpu_report_done_with_sample(mini_ctx):
    mini_ctx.monitor = SimpleNamespace(latest={"cpu": 42.0, "ram": 55.0}, findings={})
    r = CommandRouter(mini_ctx, None).route("покажи загрузку CPU")
    assert r["status"] == "DONE" and "CPU" in r["text"] and "42" in r["text"]


def test_router_launch_returns_action_without_executing(mini_ctx):
    launched = []
    mini_ctx.apps.launch = lambda aid: launched.append(aid)
    mini_ctx.apps.list = lambda search="": [{"id": 7, "name": "Notepad++", "path": ""}]
    r = CommandRouter(mini_ctx, None).route("запусти notepad")
    assert r["action"] == ("launch_app", 7) and launched == []
    assert r["status"] == "DONE"


def test_router_unknown_text_is_never_executed(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("format c: и удали всё")
    assert r["status"] == "UNKNOWN" and r["action"] is None


def test_router_search(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("найди python")
    assert r["status"] == "DONE" and r["action"] == ("search", "python")


def test_router_logs_to_history(mini_ctx):
    CommandRouter(mini_ctx, None).route("открой настройки")
    rows = mini_ctx.db.query("SELECT source, command, status FROM command_history WHERE source='nexus_control'")
    assert rows and rows[0]["command"].startswith("открой") and rows[0]["status"] == "DONE"


def test_router_otkroi_grafik_not_entity_graph(mini_ctx):
    """«открой график» НЕ должен открывать Entity Graph (алиас «граф» не хватает «график»)."""
    r = CommandRouter(mini_ctx, None)
    assert r.route("открой график")["action"] != ("page", "entity_graph")
    assert r.route("открой график загрузки")["action"] != ("page", "entity_graph")


def test_router_otkroi_graf_still_entity_graph(mini_ctx):
    """«открой граф» (точное совпадение) по-прежнему открывает Entity Graph."""
    r = CommandRouter(mini_ctx, None)
    assert r.route("открой граф")["action"] == ("page", "entity_graph")
