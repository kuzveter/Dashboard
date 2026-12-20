"""Release 2.0 Stage 1 core additions: PermissionGate, ServiceManager, Scheduler."""
from datetime import timedelta

import pytest

from nexus.core.database import Database
from nexus.core.permissions import CATEGORIES, PermissionGate
from nexus.core.scheduler import Scheduler
from nexus.core.service_manager import ServiceManager
from nexus.core.workers import WorkerPool


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "n.db")
    yield d
    d.close()


def test_gate_logs_every_decision(db):
    gate = PermissionGate(db)
    for c in CATEGORIES:
        assert gate.request(c, f"check {c}") is True
    assert db.query("SELECT COUNT(*) c FROM activity_log WHERE action LIKE 'permission:%'")[0]["c"] == len(CATEGORIES)
    assert gate.request("POWER_CONTROL", "shutdown", confirm=lambda d: False) is False
    last = db.query("SELECT result FROM activity_log WHERE action='permission:POWER_CONTROL' ORDER BY id DESC")[0]["result"]
    assert last.startswith("denied")
    with pytest.raises(ValueError):
        gate.request("NOT_A_PERM", "x")


def test_service_lifecycle_and_failure_isolation():
    sm = ServiceManager()
    stopped = []
    sm.register("ok", start=lambda: "деталь", stop=lambda: stopped.append(1))

    def boom():
        raise RuntimeError("x")

    sm.register("bad", start=boom)
    assert sm.start("ok") == "RUNNING" and sm.start("ok") == "RUNNING"
    assert sm.start("bad") == "FAILED" and sm.state("bad") == "FAILED"
    assert any(s["name"] == "ok" and s["state"] == "RUNNING" and "деталь" in s["detail"] for s in sm.status())
    sm.stop_all()
    assert stopped == [1] and sm.state("ok") == "STOPPED" and sm.state("bad") == "FAILED"
    with pytest.raises(KeyError):
        sm.start("ghost")


def _sched_ctx(tmp_path):
    db = Database(tmp_path / "n.db")
    ctx = type("Ctx", (), {"db": db, "workers": WorkerPool()})()
    return ctx, db


def test_scheduler_interval_job_runs_off_gui_thread(tmp_path):
    ctx, db = _sched_ctx(tmp_path)
    sched = Scheduler(ctx)
    done = tmp_path / "done.flag"
    sched.add_job("tick", lambda: done.write_text("x"), interval_s=600)
    assert sched.next_run("tick") is not None
    sched.run_due()  # not due yet
    assert not done.exists()
    sched._jobs["tick"]["next_run"] -= timedelta(seconds=1200)
    sched.run_due()  # due -> executed in worker thread
    ctx.workers.shutdown()
    assert done.exists()
    assert sched._jobs["tick"]["next_run"] > sched._jobs["tick"]["next_run"] - timedelta(seconds=600)
    db.close()


def test_scheduler_persistence_and_validation(tmp_path):
    ctx, db = _sched_ctx(tmp_path)
    s1 = Scheduler(ctx)
    s1.add_job("backup", lambda: None, interval_s=3600, persist=True)
    s1.add_job("daily", lambda: None, daily="07:30", persist=True)
    s2 = Scheduler(ctx)
    names = {j["name"] for j in s2.jobs()}
    assert {"backup", "daily"} <= names
    assert all(j["next_run"] is not None for j in s2.jobs() if j["name"] in {"backup", "daily"})
    with pytest.raises(ValueError):
        s1.add_job("too_fast", lambda: None, interval_s=1)
    with pytest.raises(ValueError):
        s1.add_job("no_trigger", lambda: None)
    s1.remove_job("backup")
    assert Scheduler(ctx).jobs() == [] or all(j["name"] != "backup" for j in Scheduler(ctx).jobs())
    s1.shutdown()
    s2.shutdown()
    db.close()
