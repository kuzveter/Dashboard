"""Backup Center service (spec 2.0 Module 11). ZIP archives with sha256 + integrity check,
restore that never overwrites without explicit consent, temp/venv excluded by default,
schedules via core.scheduler. Runs inside worker threads — DB access is lock-guarded."""
import hashlib
import json
import logging
import os
import zipfile
from datetime import datetime
from pathlib import Path

from nexus.core.database import now
from nexus.core.permissions import PermissionGate

log = logging.getLogger("nexus.backup")

EXCLUDE_DIRS = {".venv", "venv", "__pycache__", "node_modules", ".cache", "cache", ".pytest_cache",
                "$RECYCLE.BIN", "System Volume Information"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".tmp")


def _excluded(name: str, path: Path) -> bool:
    return name in EXCLUDE_DIRS or name.lower().endswith(EXCLUDE_SUFFIXES) or name == "Thumbs.db" or (
        not path.is_dir() and name.startswith(".") and name not in {".gitignore", ".gitattributes"})


class BackupError(Exception):
    pass


class BackupStore:
    def __init__(self, db):
        self.db = db

    def profiles(self) -> list[dict]:
        out = []
        for r in self.db.query("SELECT * FROM backup_profiles ORDER BY name"):
            out.append({"id": r["id"], "name": r["name"], "sources": json.loads(r["sources"]),
                        "dest_dir": r["dest_dir"], "schedule_kind": r["schedule_kind"],
                        "schedule_value": r["schedule_value"], "created_at": r["created_at"]})
        return out

    def add_profile(self, name: str, sources: list[str], dest_dir: str,
                    schedule_kind: str = "manual", schedule_value: str | None = None) -> int:
        if not name or not sources or not dest_dir:
            raise BackupError("нужны название, хотя бы один источник и каталог назначения")
        if schedule_kind not in ("manual", "interval", "daily"):
            raise BackupError("schedule_kind: manual|interval|daily")
        cur = self.db.execute(
            "INSERT INTO backup_profiles(name,sources,dest_dir,schedule_kind,schedule_value,created_at) VALUES(?,?,?,?,?,?)",
            (name, json.dumps(sources, ensure_ascii=False), dest_dir, schedule_kind, schedule_value, now()))
        return cur.lastrowid

    def update_profile(self, pid: int, **fields) -> None:
        allowed = {"name", "sources", "dest_dir", "schedule_kind", "schedule_value"}
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"unknown fields: {bad}")
        if "sources" in fields:
            fields["sources"] = json.dumps(fields["sources"], ensure_ascii=False)
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE backup_profiles SET {sets} WHERE id=?", (*fields.values(), pid))

    def delete_profile(self, pid: int) -> None:
        self.db.execute("DELETE FROM backup_profiles WHERE id=?", (pid,))

    def profile(self, pid: int) -> dict:
        for p in self.profiles():
            if p["id"] == pid:
                return p
        raise BackupError(f"профиль {pid} не найден")

    def history(self, profile_id: int | None = None, limit: int = 200) -> list[dict]:
        if profile_id is None:
            rows = self.db.query(
                "SELECT h.*, p.name AS profile_name FROM backup_history h LEFT JOIN backup_profiles p ON p.id=h.profile_id "
                "ORDER BY h.id DESC LIMIT ?", (limit,))
        else:
            rows = self.db.query(
                "SELECT h.*, p.name AS profile_name FROM backup_history h LEFT JOIN backup_profiles p ON p.id=h.profile_id "
                "WHERE h.profile_id=? ORDER BY h.id DESC LIMIT ?", (profile_id, limit))
        return [dict(r) for r in rows]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_profile(db, profile_id: int) -> dict:
    """Create the archive (blocking; call from a worker thread). Integrity-checked, sha256 recorded."""
    store = BackupStore(db)
    p = store.profile(profile_id)
    dest = Path(p["dest_dir"])
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = dest / f"{p['name']}-{stamp}.zip"
    files = 0
    roots: list[tuple[Path, str]] = []
    used_prefixes: set[str] = set()
    for s in p["sources"]:
        sp = Path(s)
        if not sp.exists():
            log.warning("backup source missing: %s", s)
            continue
        prefix = sp.name or sp.drive.replace(":", "") or "root"
        while prefix in used_prefixes:
            prefix += "_"
        used_prefixes.add(prefix)
        roots.append((sp, prefix))
    if not roots:
        raise BackupError("ни один источник не существует")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for root, prefix in roots:
            if root.is_file():
                z.write(root, f"{prefix}/{root.name}")
                files += 1
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not _excluded(d, Path(dirpath) / d)]
                for fn in filenames:
                    full = Path(dirpath) / fn
                    if _excluded(fn, full):
                        continue
                    rel = full.relative_to(root)
                    z.write(full, f"{prefix}/{rel.as_posix()}")
                    files += 1
    integrity = "FAILED"
    with zipfile.ZipFile(archive) as z:
        bad = z.testzip()
        integrity = "OK" if bad is None else f"FAILED: {bad}"
    size = archive.stat().st_size
    sha = _sha256(archive)
    db.execute("INSERT INTO backup_history(profile_id,ts,archive_path,size_bytes,files,sha256,integrity) VALUES(?,?,?,?,?,?,?)",
               (profile_id, now(), str(archive), size, files, sha, integrity))
    db.log_activity(f"backup:{p['name']}", f"{integrity}, файлов {files}, {size} байт", "backup_center")
    return {"archive": str(archive), "files": files, "size_bytes": size, "sha256": sha, "integrity": integrity}


def restore(db, archive_path: str, dest_dir: str, overwrite: bool = False) -> dict:
    """Restore a NEXUS DESK backup archive. Existing files are skipped unless overwrite=True
    (UI must confirm overwrite explicitly). Path traversal entries are rejected."""
    gate = PermissionGate(db)
    if overwrite:
        if not gate.request("WRITE_FILES", f"восстановление с перезаписью в {dest_dir}", confirm=None, source="backup_center"):
            raise BackupError("действие не подтверждено")
    src = Path(archive_path)
    if not src.is_file():
        raise BackupError(f"архив не найден: {archive_path}")
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    restored, skipped = [], []
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile as e:
        raise BackupError(f"архив повреждён: {e}") from e
    with z:
        if z.testzip() is not None:
            raise BackupError("архив повреждён (testzip failed)")
        for info_ in z.infolist():
            name = info_.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                skipped.append(f"{name} (небезопасный путь)")
                continue
            target = dest / name
            if target.exists() and not overwrite:
                skipped.append(name)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info_) as fsrc, open(target, "wb") as fdst:
                while True:
                    chunk = fsrc.read(1024 * 1024)
                    if not chunk:
                        break
                    fdst.write(chunk)
            restored.append(name)
    db.log_activity("backup:restore", f"файлов {len(restored)}, пропущено {len(skipped)}", "backup_center")
    return {"restored": len(restored), "skipped": skipped[:50], "dest": str(dest)}


def register_scheduled(ctx) -> str:
    """Service hook: put scheduled profiles on the shared scheduler. Called at startup."""
    store = BackupStore(ctx.db)
    n = 0
    for p in store.profiles():
        job = f"backup:{p['id']}"
        fn = lambda pid=p["id"]: run_profile(ctx.db, pid)
        try:
            if p["schedule_kind"] == "interval":
                minutes = max(5, int(p["schedule_value"] or 60))
                ctx.scheduler.add_job(job, fn, interval_s=minutes * 60, persist=True)
                n += 1
            elif p["schedule_kind"] == "daily" and p["schedule_value"]:
                ctx.scheduler.add_job(job, fn, daily=p["schedule_value"], persist=True)
                n += 1
        except ValueError as e:
            log.warning("schedule for profile %s rejected: %s", p["id"], e)
    return f"запланировано профилей: {n}"
