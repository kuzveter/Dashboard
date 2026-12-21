"""NEXUS CONTROL v2 (plan Task 1): version query + workspace launch (allowlist, injectable detector)."""
from nexus.core.application import AppContext
from nexus.core.control import CommandRouter

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path / "ctxdata")


def _det(**tools):
    """Detector factory: id → (found, version)."""
    out = [{"id": tid, "title": tid.title(), "found": f, "version": v,
            "status": "OK" if f else "UNAVAILABLE"} for tid, (f, v) in tools.items()]
    return lambda: out


def _profile(mini_ctx, name):
    mini_ctx.db.execute("INSERT INTO automation_profiles(name, created_at) VALUES(?, ?)",
                        (name, "2026-12-20T00:00:00"))
    return mini_ctx.db.query("SELECT id FROM automation_profiles WHERE name=?", (name,))[0]["id"]


def test_version_query_found(mini_ctx):
    r = CommandRouter(mini_ctx, None, detector=_det(python=(True, "3.12.10")))
    res = r.route("версия python")
    assert res["status"] == "DONE" and "3.12.10" in res["text"]


def test_version_query_unavailable(mini_ctx):
    r = CommandRouter(mini_ctx, None, detector=_det(git=(False, None)))
    res = r.route("версия git")
    assert res["status"] == "DONE" and "UNAVAILABLE" in res["text"]


def test_version_query_detector_raises(mini_ctx):
    def boom():
        raise RuntimeError("wmi down")
    r = CommandRouter(mini_ctx, None, detector=boom)
    assert r.route("версия python")["status"] == "FAILED"


def test_version_query_all_tools(mini_ctx):
    r = CommandRouter(mini_ctx, None, detector=_det(python=(True, "3.12.10"), git=(True, "2.39")))
    res = r.route("проверь версии")
    assert res["status"] == "DONE" and "3.12.10" in res["text"] and "2.39" in res["text"]


def test_version_query_unknown_names(mini_ctx):
    r = CommandRouter(mini_ctx, None, detector=_det(python=(True, "3.12")))
    assert r.route("версия квантовый")["status"] == "UNKNOWN"


def test_version_query_russian_alias(mini_ctx):
    r = CommandRouter(mini_ctx, None, detector=_det(python=(True, "3.12.10")))
    res = r.route("какая версия пайтон")
    assert res["status"] == "DONE" and "3.12.10" in res["text"]


def test_workspace_launch_found(mini_ctx):
    pid = _profile(mini_ctx, "Dev Setup")
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти окружение dev setup")
    assert res["status"] == "DONE" and res["action"] == ("run_automation", pid)


def test_workspace_launch_case_insensitive(mini_ctx):
    pid = _profile(mini_ctx, "Dev Setup")
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти рабочее окружение DEV SETUP")
    assert res["status"] == "DONE" and res["action"] == ("run_automation", pid)


def test_workspace_launch_partial(mini_ctx):
    pid = _profile(mini_ctx, "Daily Backup Routine")
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти окружение backup")
    assert res["status"] == "DONE" and res["action"] == ("run_automation", pid)


def test_workspace_launch_not_found(mini_ctx):
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти окружение несуществующее")
    assert res["status"] == "UNKNOWN" and res["action"] is None


def test_workspace_launch_does_not_execute(mini_ctx):
    """Роутер не запускает сценарий — только формирует action."""
    _profile(mini_ctx, "Dev Setup")
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти окружение dev setup")
    assert res["action"][0] == "run_automation"   # execution happens later in run_search_action
