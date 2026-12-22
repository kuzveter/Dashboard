"""SQLite with versioned migrations, foreign keys, backup/restore. SQL lives in core/migrations.py."""
import logging
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from nexus.core.migrations import MIGRATIONS, SCHEMA_VERSION  # re-exported for compatibility

log = logging.getLogger("nexus.database")

__all__ = ["MIGRATIONS", "SCHEMA_VERSION", "Database", "now"]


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
        # Unicode-aware lower() для регистронезависимого поиска: SQLite's LIKE сворачивает регистр
        # только для ASCII, кириллица не матчилась бы («Диски» !~ «диски») — cleanup
        c.create_function("nlower", 1, lambda s: s.lower() if isinstance(s, str) else s)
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
