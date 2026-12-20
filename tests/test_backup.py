"""Backup Center (Release 2.0 Module 11): archive engine, integrity, restore safety, schedules."""
import zipfile
from types import SimpleNamespace

import pytest

from nexus.core.database import Database
from nexus.core.scheduler import Scheduler
from nexus.core.workers import WorkerPool
from nexus.modules.backup_center import service as bs


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "n.db")
    yield d
    d.close()


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "data"
    src.mkdir()
    (src / "important.txt").write_text("v1")
    (src / ".venv").mkdir()
    (src / ".venv" / "pyvenv.cfg").write_text("x")
    (src / "__pycache__").mkdir()
    (src / "__pycache__" / "m.pyc").write_bytes(b"x")
    (src / "junk.tmp").write_text("x")
    return src


def test_run_profile_excludes_temp_and_records_history(db, tmp_path, source):
    st = bs.BackupStore(db)
    pid = st.add_profile("proj", [str(source)], str(tmp_path / "backups"))
    res = bs.run_profile(db, pid)
    assert res["integrity"] == "OK" and res["files"] == 1  # only important.txt; venv/pycache/tmp excluded
    assert len(res["sha256"]) == 64
    with zipfile.ZipFile(res["archive"]) as z:
        assert z.namelist() == ["data/important.txt"]  # prefix = source folder name
    h = st.history()
    assert len(h) == 1 and h[0]["profile_id"] == pid and h[0]["integrity"] == "OK" and h[0]["size_bytes"] > 0


def test_restore_safety(db, tmp_path, source):
    st = bs.BackupStore(db)
    pid = st.add_profile("proj", [str(source)], str(tmp_path / "backups"))
    res = bs.run_profile(db, pid)
    target = tmp_path / "restored"
    r1 = bs.restore(db, res["archive"], str(target))
    assert r1["restored"] == 1 and r1["skipped"] == []
    file = target / "data" / "important.txt"
    file.write_text("CHANGED")
    r2 = bs.restore(db, res["archive"], str(target))  # overwrite=False skips existing
    assert r2["restored"] == 0 and r2["skipped"] == ["data/important.txt"]
    assert file.read_text() == "CHANGED"
    r3 = bs.restore(db, res["archive"], str(target), overwrite=True)
    assert r3["restored"] == 1 and file.read_text() == "v1"


def test_restore_rejects_path_traversal(db, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../evil.txt", "x")
        z.writestr("/abs.txt", "x")
    r = bs.restore(db, str(evil), str(tmp_path / "out"))
    assert len(r["skipped"]) == 2 and all("небезопасный путь" in s for s in r["skipped"])
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "abs.txt").exists()


def test_restore_rejects_corrupt_archive(db, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip" * 10)
    with pytest.raises(bs.BackupError):
        bs.restore(db, str(bad), str(tmp_path / "out"))
    with pytest.raises(bs.BackupError):
        bs.restore(db, str(tmp_path / "missing.zip"), str(tmp_path / "out"))


def test_store_validation_and_missing_sources(db, tmp_path):
    st = bs.BackupStore(db)
    with pytest.raises(bs.BackupError):
        st.add_profile("", ["x"], "y")
    with pytest.raises(bs.BackupError):
        st.add_profile("n", [], "y")
    with pytest.raises(bs.BackupError):
        st.add_profile("n", ["x"], "y", schedule_kind="weekly")
    with pytest.raises(ValueError):
        st.update_profile(1, bogus=1)
    pid = st.add_profile("ghost", [str(tmp_path / "nonexistent")], str(tmp_path / "b2"))
    with pytest.raises(bs.BackupError):
        bs.run_profile(db, pid)  # no existing sources
    st.update_profile(pid, name="renamed")
    assert st.profile(pid)["name"] == "renamed"


def test_register_scheduled(tmp_path):
    db = Database(tmp_path / "n.db")
    st = bs.BackupStore(db)
    st.add_profile("i", ["x"], str(tmp_path), schedule_kind="interval", schedule_value="30")
    st.add_profile("d", ["x"], str(tmp_path), schedule_kind="daily", schedule_value="07:00")
    st.add_profile("m", ["x"], str(tmp_path))  # manual -> not scheduled
    workers = WorkerPool()
    sched = Scheduler(SimpleNamespace(db=db, workers=workers))
    ctx = SimpleNamespace(db=db, workers=workers, scheduler=sched)
    assert bs.register_scheduled(ctx) == "запланировано профилей: 2"
    names = {j["name"] for j in sched.jobs()}
    assert {"backup:1", "backup:2"} <= names and "backup:3" not in names
    sched.shutdown()
    db.close()
