"""SQLite with versioned migrations, foreign keys, backup/restore."""
import logging
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger("nexus.database")

MIGRATIONS: list[tuple[int, str]] = [
    (1, """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE application_categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE applications (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT, source TEXT,
  identifier TEXT UNIQUE, category_id INTEGER REFERENCES application_categories(id) ON DELETE SET NULL,
  favorite INTEGER NOT NULL DEFAULT 0, available INTEGER NOT NULL DEFAULT 1, discovered_at TEXT NOT NULL);
CREATE INDEX idx_applications_name ON applications(name);
CREATE TABLE application_launches (
  id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  launched_at TEXT NOT NULL);
CREATE INDEX idx_launches_app_time ON application_launches(application_id, launched_at);
CREATE TABLE projects (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL UNIQUE, type TEXT,
  favorite INTEGER NOT NULL DEFAULT 0, excluded INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'detected', last_modified TEXT);
CREATE TABLE project_metadata (
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  key TEXT NOT NULL, value TEXT, PRIMARY KEY(project_id, key));
CREATE TABLE ai_tools (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, version TEXT, path TEXT, kind TEXT,
  source TEXT, status TEXT NOT NULL DEFAULT 'UNKNOWN', detected_at TEXT);
CREATE TABLE ai_models (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, format TEXT, path TEXT NOT NULL UNIQUE,
  size_bytes INTEGER, file_count INTEGER, quantization TEXT, engine TEXT);
CREATE TABLE ai_projects (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, work_path TEXT,
  model_id INTEGER REFERENCES ai_models(id) ON DELETE SET NULL,
  tool_id INTEGER REFERENCES ai_tools(id) ON DELETE SET NULL,
  notes TEXT, state TEXT);
CREATE TABLE system_metrics (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX idx_metrics_metric_ts ON system_metrics(metric, ts);
CREATE TABLE system_events (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL, details TEXT);
CREATE TABLE notifications (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL,
  body TEXT, action TEXT, dedupe_key TEXT, read INTEGER NOT NULL DEFAULT 0);
CREATE INDEX idx_notifications_dedupe ON notifications(dedupe_key, ts);
CREATE TABLE user_groups (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, scope TEXT NOT NULL DEFAULT 'bookmarks');
CREATE TABLE bookmarks (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, title TEXT,
  group_id INTEGER REFERENCES user_groups(id) ON DELETE SET NULL, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE activity_log (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, action TEXT NOT NULL, result TEXT NOT NULL, source TEXT NOT NULL);
"""),
    (2, """
ALTER TABLE applications ADD COLUMN group_id INTEGER REFERENCES user_groups(id) ON DELETE SET NULL;
ALTER TABLE projects ADD COLUMN note TEXT;
"""),
]

SCHEMA_VERSION = MIGRATIONS[-1][0]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.conn = self._open()
        self.migrate()

    def _open(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> None:
        with self._lock:
            cur = self.version()
            for ver, sql in MIGRATIONS:
                if ver <= cur:
                    continue
                try:
                    self.conn.executescript("BEGIN;" + sql + f"PRAGMA user_version={ver};COMMIT;")
                except sqlite3.Error:
                    self.conn.rollback()
                    log.exception("migration %s failed", ver)
                    raise
                log.info("migrated to schema %s", ver)

    def execute(self, sql: str, params=()):
        with self._lock, self.conn:
            return self.conn.execute(sql, params)

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def integrity_ok(self) -> bool:
        with self._lock:
            return self.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def get_setting(self, key: str, default=None):
        r = self.query("SELECT value FROM settings WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def set_setting(self, key: str, value: str) -> None:
        self.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def log_activity(self, action: str, result: str, source: str = "ui") -> None:
        self.execute("INSERT INTO activity_log(ts,action,result,source) VALUES(?,?,?,?)", (now(), action, result, source))

    def backup(self, backup_dir: Path) -> Path:
        backup_dir.mkdir(parents=True, exist_ok=True)
        dest = backup_dir / f"nexus-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
        with self._lock:
            out = sqlite3.connect(dest)
            try:
                self.conn.backup(out)
            finally:
                out.close()
        return dest

    def restore(self, backup_file: Path) -> None:
        """Validate the backup, keep the current DB as .before-restore, then swap."""
        probe = sqlite3.connect(backup_file)
        try:
            if probe.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("backup failed integrity check")
        finally:
            probe.close()
        with self._lock:
            self.conn.close()
            if self.path.exists():
                shutil.copy2(self.path, self.path.with_suffix(".before-restore"))
            for ext in ("-wal", "-shm"):
                Path(str(self.path) + ext).unlink(missing_ok=True)
            shutil.copy2(backup_file, self.path)
            self.conn = self._open()
            self.migrate()

    def close(self) -> None:
        with self._lock:
            self.conn.close()
