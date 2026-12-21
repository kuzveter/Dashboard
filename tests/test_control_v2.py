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


# ---- Task 2: run_automation в run_search_action (confirm + пул)
from nexus.ui.main_window import MainWindow
import pytest as _pytest


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


def _profile_row(mini_ctx, name):
    mini_ctx.db.execute("INSERT INTO automation_profiles(name, created_at) VALUES(?, ?)",
                        (name, "2026-12-20T00:00:00"))
    return mini_ctx.db.query("SELECT id FROM automation_profiles WHERE name=?", (name,))[0]["id"]


def test_run_automation_confirm_denied(window, mini_ctx, qtbot, monkeypatch):
    pid = _profile_row(mini_ctx, "Dev Setup")
    calls = []
    monkeypatch.setattr("nexus.ui.main_window.confirm", lambda *a, **k: False)
    import nexus.modules.automation_center.service as auto
    monkeypatch.setattr(auto, "run_profile", lambda ctx, pid: calls.append(pid))
    window.run_search_action({"action": ("run_automation", pid)})
    assert calls == []                                   # сценарий НЕ запущен
    assert "отменён" in window.status.text()


def test_run_automation_confirm_accepted(window, mini_ctx, qtbot, monkeypatch):
    pid = _profile_row(mini_ctx, "Dev Setup")
    monkeypatch.setattr("nexus.ui.main_window.confirm", lambda *a, **k: True)
    import nexus.modules.automation_center.service as auto
    def fake_run(ctx, p):
        return {"name": "Dev Setup", "results": [{"kind": "launch", "ok": True, "detail": "ok"},
                                                 {"kind": "open", "ok": False, "detail": "err"}]}
    monkeypatch.setattr(auto, "run_profile", fake_run)
    window.run_search_action({"action": ("run_automation", pid)})
    qtbot.waitUntil(lambda: "шагов" in window.status.text(), timeout=5000)
    assert "1/2" in window.status.text()                 # честный счётчик шагов


def test_run_automation_resolves_name(window, mini_ctx, qtbot, monkeypatch):
    pid = _profile_row(mini_ctx, "Daily Backup")
    asked = []
    monkeypatch.setattr("nexus.ui.main_window.confirm", lambda parent, title, text: asked.append(text) or True)
    import nexus.modules.automation_center.service as auto
    monkeypatch.setattr(auto, "run_profile", lambda ctx, p: {"name": "Daily Backup", "results": []})
    window.run_search_action({"action": ("run_automation", pid)})
    assert asked and "Daily Backup" in asked[0]          # имя резолвится из БД для подтверждения


# ---- drive-by: существующий баг run_now на странице автоматизации (неверная конвенция submit)
def test_automation_run_now_submits_without_typeerror(window, mini_ctx, qtbot, monkeypatch):
    """Регресс: run_now звал submit(run_profile, ctx, pid, on_result=…, on_error=…) → TypeError
    (multiple values for on_result). После фикса сценарий запускается корректно (с confirm)."""
    page = window.pages["automation_center"]
    mini_ctx.db.execute("INSERT INTO automation_profiles(name, created_at) VALUES(?, ?)",
                        ("S", "2026-12-20T00:00:00"))
    page.reload()
    page.table.selectRow(0)
    import nexus.modules.automation_center.service as auto
    monkeypatch.setattr("nexus.ui.pages.automation_center_page.confirm", lambda *a, **k: True)
    done = []
    monkeypatch.setattr(auto, "run_profile", lambda ctx, pid: {"name": "S", "results": [{"ok": True, "kind": "x", "detail": ""}]})
    monkeypatch.setattr(page, "_run_done", lambda res: done.append(res))   # без модального info
    monkeypatch.setattr(page, "_run_fail", lambda msg: None)
    page.run_now()                       # RED до фикса: TypeError при submit
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert done and done[0]["name"] == "S"


def test_automation_run_now_confirm_denied(window, mini_ctx, qtbot, monkeypatch):
    """Finding 3: запуск сценария со страницы — опасное действие, нужен confirm; отклонён → не запускается."""
    page = window.pages["automation_center"]
    mini_ctx.db.execute("INSERT INTO automation_profiles(name, created_at) VALUES(?, ?)",
                        ("S", "2026-12-20T00:00:00"))
    page.reload()
    page.table.selectRow(0)
    import nexus.modules.automation_center.service as auto
    calls = []
    monkeypatch.setattr("nexus.ui.pages.automation_center_page.confirm", lambda *a, **k: False)
    monkeypatch.setattr(auto, "run_profile", lambda ctx, pid: calls.append(pid))
    page.run_now()
    assert calls == []                                   # сценарий НЕ запущен
    assert "отменён" in page.status.text()


def test_backup_run_now_submits_without_typeerror(window, mini_ctx, qtbot, monkeypatch):
    """Регресс того же класса бага: backup run_now/restore звали submit с неверной конвенцией."""
    page = window.pages["backup_center"]
    mini_ctx.db.execute("INSERT INTO backup_profiles(name, sources, dest_dir, created_at) VALUES(?,?,?,?)",
                        ("B", "[]", str(mini_ctx.data_dir), "2026-12-20T00:00:00"))
    page.reload()
    page.table.selectRow(0)
    import nexus.modules.backup_center.service as bs
    done = []
    monkeypatch.setattr(bs, "run_profile", lambda db, pid: {"name": "B", "results": []})
    monkeypatch.setattr(page, "_run_done", lambda res: done.append(res))
    monkeypatch.setattr(page, "_run_fail", lambda msg: None)
    page.run_now()                       # RED до фикса: TypeError при submit
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert done and done[0]["name"] == "B"


def test_workspace_launch_no_name_is_unknown(mini_ctx):
    """Finding 5: «запусти окружение» без имени → честный UNKNOWN с подсказкой, не «программа не найдена»."""
    r = CommandRouter(mini_ctx, None)
    res = r.route("запусти окружение")
    assert res["status"] == "UNKNOWN" and res["action"] is None
    assert "название" in res["text"]


def test_run_automation_denied_logs_cancelled(window, mini_ctx, qtbot, monkeypatch):
    """Finding 6: отклонённый запуск записывается в журнал как CANCELLED (не остаётся только DONE из route)."""
    pid = _profile_row(mini_ctx, "Dev Setup")
    monkeypatch.setattr("nexus.ui.main_window.confirm", lambda *a, **k: False)
    window.run_search_action({"action": ("run_automation", pid)})
    rows = mini_ctx.db.query("SELECT status FROM command_history WHERE source='run_automation'")
    assert rows and rows[-1]["status"] == "CANCELLED"
