"""Automation Center (Release 2.0 Module 12): whitelisted actions, engine, scheduling."""
from types import SimpleNamespace

import pytest

from nexus.core.database import Database
from nexus.core.scheduler import Scheduler
from nexus.core.workers import WorkerPool
from nexus.modules.automation_center import service as auto


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def add(self, category, title, body="", action=None, **kw):
        self.sent.append((category, title, body, action))


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "n.db")
    yield d
    d.close()


def make_ctx(db, notifier=None):
    return SimpleNamespace(db=db, notifier=notifier if notifier is not None else FakeNotifier(),
                           projects=None, workers=WorkerPool(),
                           scheduler=Scheduler(SimpleNamespace(db=db, workers=None)))


def test_store_crud_and_action_validation(db):
    st = auto.AutomationStore(db)
    pid = st.add_profile("Work start", "утренний сценарий", trigger_kind="interval", trigger_value="30")
    st.set_actions(pid, [("notify", {"title": "Привет", "body": "начинаем"}), ("open_folder", {"path": "C:/"})])
    prof = st.profile(pid)
    assert prof["steps"] == 2 and prof["trigger_kind"] == "interval"
    acts = st.actions(pid)
    assert [a["kind"] for a in acts] == ["notify", "open_folder"] and acts[0]["params"]["title"] == "Привет"
    with pytest.raises(ValueError):
        st.set_actions(pid, ["os.system", {}])  # not a tuple either way: rejected
    with pytest.raises(ValueError):
        st.set_actions(pid, [("os.system", {})])
    with pytest.raises(ValueError):
        st.update_profile(pid, bogus=1)
    with pytest.raises(auto.AutomationError):
        st.add_profile("", trigger_kind="manual")
    with pytest.raises(auto.AutomationError):
        st.add_profile("x", trigger_kind="weekly")
    st.update_profile(pid, enabled=True)
    assert st.profile(pid)["enabled"] is True
    st.delete_profile(pid)
    with pytest.raises(auto.AutomationError):
        st.profile(pid)


def test_engine_runs_whitelisted_steps_and_logs(db):
    ctx = make_ctx(db)
    st = auto.AutomationStore(ctx.db)
    pid = st.add_profile("Morning")
    st.set_actions(pid, [
        ("notify", {"title": "Старт", "body": "поехали"}),
        ("check_system", {"cpu_max": 99, "ram_max": 99}),
        ("launch_app", {"path": "Z:/no/such/exe.exe"}),   # missing file -> FAILED, nothing executed
        ("run_backup_profile", {"profile_id": "999"}),    # unknown profile -> FAILED
        ("open_vscode", {"path": "Z:/no/such/dir"}),      # missing dir -> FAILED
    ])
    res = auto.run_profile(ctx, pid)
    kinds = [r["kind"] for r in res["results"]]
    assert kinds == ["notify", "check_system", "launch_app", "run_backup_profile", "open_vscode"]
    assert res["results"][0]["ok"] and res["results"][1]["ok"]
    assert not res["results"][2]["ok"] and "не найден" in res["results"][2]["detail"]
    assert not res["results"][3]["ok"]
    assert not res["results"][4]["ok"]
    assert ctx.notifier.sent and ctx.notifier.sent[0][1] == "Старт"
    row = ctx.db.query("SELECT result FROM activity_log WHERE action='automation:Morning'")[0]["result"]
    assert "шагов 5" in row and "успешно 2" in row


def test_automation_gated_actions_log_permission(db, tmp_path, monkeypatch):
    """deferred-minor fix: open_*/terminal/backup actions проходят PermissionGate (аудит-лог)."""
    popped, started = [], []
    monkeypatch.setattr(auto.subprocess, "Popen", lambda *a, **kw: popped.append(a))
    monkeypatch.setattr(auto.os, "startfile", lambda p: started.append(p))
    import nexus.modules.backup_center.service as bcs
    monkeypatch.setattr(bcs, "run_profile", lambda db_, pid_: {"archive": "x.zip", "integrity": "ok"})
    ctx = make_ctx(db)
    st = auto.AutomationStore(ctx.db)
    pid = st.add_profile("Gated")
    st.set_actions(pid, [
        ("open_folder", {"path": str(tmp_path)}),
        ("open_terminal", {"path": str(tmp_path)}),
        ("run_backup_profile", {"profile_id": 1}),
    ])
    res = auto.run_profile(ctx, pid)
    assert all(r["ok"] for r in res["results"]), res["results"]
    logs = [r["action"] for r in ctx.db.query("SELECT action FROM activity_log WHERE action LIKE 'permission:%'")]
    assert logs.count("permission:EXECUTE_APPLICATION") == 2   # open_folder + open_terminal
    assert logs.count("permission:WRITE_FILES") == 1           # run_backup_profile
    assert started and popped                                   # side effects вызваны через моки


def test_engine_reports_unknown_kind(db):
    ctx = make_ctx(db)
    st = auto.AutomationStore(ctx.db)
    pid = st.add_profile("Broken")
    ctx.db.execute("INSERT INTO automation_actions(profile_id,position,kind,params) VALUES(?,?,?,?)", (pid, 0, "os.system", "{}"))
    res = auto.run_profile(ctx, pid)
    assert res["results"][0]["ok"] is False and "неизвестный тип" in res["results"][0]["detail"]


def test_backup_step_executes_real_profile(db, tmp_path):
    from nexus.modules.backup_center.service import BackupStore
    ctx = make_ctx(db)
    src = tmp_path / "s"; src.mkdir(); (src / "a.txt").write_text("x")
    bpid = BackupStore(db).add_profile("p", [str(src)], str(tmp_path / "b"))
    st = auto.AutomationStore(db)
    pid = st.add_profile("Backup scenario")
    st.set_actions(pid, [("run_backup_profile", {"profile_id": str(bpid)})])
    res = auto.run_profile(ctx, pid)
    assert res["results"][0]["ok"] and "OK" in res["results"][0]["detail"]


def test_register_scheduled_and_login(tmp_path, db):
    st = auto.AutomationStore(db)
    st.add_profile("i", trigger_kind="interval", trigger_value="15", enabled=True)
    st.add_profile("d", trigger_kind="daily", trigger_value="08:00", enabled=True)
    st.add_profile("off", trigger_kind="interval", trigger_value="15", enabled=False)
    st.add_profile("l", trigger_kind="login", enabled=True)
    ctx = make_ctx(db)
    assert auto.register_scheduled(ctx) == "активных сценариев: 3"
    names = {j["name"] for j in ctx.scheduler.jobs()}
    assert "automation:1" in names and "automation:2" in names
    assert "automation:3" not in names  # disabled
    ctx.workers.shutdown()
    ctx.scheduler.shutdown()
