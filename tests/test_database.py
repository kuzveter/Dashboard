import sqlite3
import pytest
from nexus.core.database import SCHEMA_VERSION, Database

TABLES = {"settings","applications","application_categories","application_launches","projects","project_metadata",
          "ai_tools","ai_models","ai_projects","system_metrics","system_events","notifications","bookmarks",
          "user_groups","activity_log",
          "hardware_devices","backup_profiles","backup_history","automation_profiles","automation_actions",
          "plugins","plugin_permissions"}


def test_schema_created(tmp_path):
    db = Database(tmp_path / "n.db")
    names = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert TABLES <= names and db.version() == SCHEMA_VERSION and db.integrity_ok()


def test_foreign_keys_enforced(tmp_path):
    db = Database(tmp_path / "n.db")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO application_launches(application_id,launched_at) VALUES(999,'x')")


def test_migrate_idempotent_and_settings(tmp_path):
    p = tmp_path / "n.db"
    db = Database(p); db.set_setting("a", "1"); db.close()
    db = Database(p)
    assert db.get_setting("a") == "1" and db.version() == SCHEMA_VERSION


def test_backup_restore(tmp_path):
    db = Database(tmp_path / "n.db")
    db.set_setting("k", "before")
    b = db.backup(tmp_path / "bk")
    db.set_setting("k", "after")
    db.restore(b)
    assert db.get_setting("k") == "before"


def test_restore_rejects_corrupt(tmp_path):
    db = Database(tmp_path / "n.db")
    bad = tmp_path / "bad.db"; bad.write_bytes(b"not a database" * 100)
    with pytest.raises(Exception):
        db.restore(bad)
    db.set_setting("k", "v")  # DB still usable
