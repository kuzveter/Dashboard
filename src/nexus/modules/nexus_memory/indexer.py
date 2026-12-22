"""NEXUS MEMORY file indexer — metadata only (plan increment 2 Task 2, spec 3.0 §6.17).
Only user-selected directories are walked; file CONTENT is never read. Standard
build/VCS directories are always excluded. Every scan is cancel-able and batched."""
import logging
import os
import threading
from datetime import datetime

log = logging.getLogger("nexus.memory.indexer")

EXCLUDES = frozenset({".git", ".venv", "__pycache__", "node_modules", "dist", "build", ".idea", ".vscode"})


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class FileIndexer:
    def __init__(self, db):
        self.db = db

    # ---- locations
    def add_location(self, path: str) -> int:
        p = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(p):
            raise ValueError(f"Каталог не найден: {p}")
        with self.db._lock, self.db.conn:
            row = self.db.conn.execute("SELECT id FROM indexed_locations WHERE path=?", (p,)).fetchone()
            if row:
                return row["id"]
            return self.db.conn.execute(
                "INSERT INTO indexed_locations(path,added_at) VALUES(?,?)", (p, _now())).lastrowid

    def locations(self) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM indexed_locations ORDER BY id")]

    def set_enabled(self, location_id: int, enabled: bool) -> None:
        self.db.execute("UPDATE indexed_locations SET enabled=? WHERE id=?", (1 if enabled else 0, location_id))

    def remove_location(self, location_id: int) -> None:
        self.db.execute("DELETE FROM indexed_locations WHERE id=?", (location_id,))

    # ---- scanning
    def _walk_batches(self, root: str, cancel: threading.Event | None, batch: int):
        buf = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDES]
            if cancel is not None and cancel.is_set():
                return
            for name in filenames:
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                    buf.append((full, name, os.path.splitext(name)[1].lower(), st.st_size,
                                datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")))
                except OSError:
                    continue          # raced deletion / permission: file is skipped, not invented
                if len(buf) >= batch:
                    yield buf
                    buf = []
            if cancel is not None and cancel.is_set():
                return
        if buf:
            yield buf

    def scan(self, location_id: int, cancel: threading.Event | None = None, batch: int = 200) -> dict:
        """Upsert-then-prune (review fix 5): existing rows stay visible during the walk;
        rows whose files disappeared are pruned at the end; cancel keeps partial rows
        but does NOT fake a fresh indexed_at (review fix 8)."""
        rows = self.db.query("SELECT * FROM indexed_locations WHERE id=?", (location_id,))
        if not rows:
            raise ValueError("location not found")
        loc = dict(rows[0])
        if not loc["enabled"]:
            raise ValueError("Каталог отключён — включите его перед сканированием")
        root = loc["path"]
        if not os.path.isdir(root):
            raise FileNotFoundError(f"Каталог больше не существует: {root}")

        seen: set[str] = set()
        cancelled = False
        for buf in self._walk_batches(root, cancel, batch):
            with self.db._lock, self.db.conn:
                self.db.conn.executemany(
                    "INSERT OR REPLACE INTO knowledge_files(location_id,path,name,ext,size_bytes,mtime) VALUES(?,?,?,?,?,?)",
                    [(location_id, p, n, e, s, m) for p, n, e, s, m in buf])
            seen.update(p for p, *_ in buf)
            if cancel is not None and cancel.is_set():
                cancelled = True
                break
        if cancel is not None and cancel.is_set():   # отменён до первого батча (review fix 8)
            cancelled = True
        if not cancelled:
            # prune: пути, исчезнувшие с диска (владелец — этот каталог)
            stale = [r["path"] for r in self.db.query(
                "SELECT path FROM knowledge_files WHERE location_id=?", (location_id,)) if r["path"] not in seen]
            with self.db._lock, self.db.conn:
                for i in range(0, len(stale), 500):
                    marks = ",".join("?" for _ in stale[i:i + 500])
                    self.db.conn.execute(
                        f"DELETE FROM knowledge_files WHERE location_id=? AND path IN ({marks})",
                        [location_id, *stale[i:i + 500]])
        files = self.db.query("SELECT COUNT(*) AS c FROM knowledge_files WHERE location_id=?", (location_id,))[0]["c"]
        if not cancelled:
            self.db.execute("UPDATE indexed_locations SET indexed_at=?, files=? WHERE id=?",
                            (_now(), files, location_id))
        else:
            self.db.execute("UPDATE indexed_locations SET files=? WHERE id=?", (files, location_id))
        return {"files": files, "cancelled": cancelled, "scanned": not cancelled}

    # ---- search
    def search_files(self, query: str, location_id: int | None = None, limit: int = 200) -> list[dict]:
        q = (query or "").strip().lower()
        if not q:
            return []
        esc = "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        sql = "SELECT path, name, ext, size_bytes, mtime FROM knowledge_files WHERE nlower(name) LIKE nlower(?) ESCAPE '\\'"
        params: list = [esc]
        if location_id is not None:
            sql += " AND location_id=?"
            params.append(location_id)
        sql += " ORDER BY name LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self.db.query(sql, params)]

    def indexed_stats(self) -> dict:
        locs = self.db.query("SELECT COUNT(*) AS c FROM indexed_locations")[0]["c"]
        files = self.db.query("SELECT COUNT(*) AS c FROM knowledge_files")[0]["c"]
        return {"locations": locs, "files": files}
