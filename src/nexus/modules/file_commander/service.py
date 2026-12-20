"""Read-only by default. Mutating operations need an explicit plan (list of affected objects) and confirm=True."""
import fnmatch
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {
    "Изображения": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".tiff"},
    "Видео": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"},
    "Аудио": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
    "Документы": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".odt", ".rtf"},
    "Архивы": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Код": {".py", ".js", ".ts", ".cpp", ".c", ".h", ".java", ".rs", ".go", ".cs", ".json", ".html", ".css"},
}


def quick_access() -> list[tuple[str, str]]:
    h = Path.home()
    names = [("Рабочий стол", "Desktop"), ("Документы", "Documents"), ("Загрузки", "Downloads"),
             ("Изображения", "Pictures"), ("Видео", "Videos"), ("Музыка", "Music")]
    return [(t, str(h / d)) for t, d in names if (h / d).is_dir()]


@dataclass
class SearchQuery:
    root: str
    pattern: str = ""            # glob mask (*.py) or plain substring
    extensions: tuple[str, ...] = ()
    file_type: str | None = None
    min_size: int | None = None
    max_size: int | None = None
    modified_after: float | None = None
    modified_before: float | None = None
    max_depth: int = 8
    max_results: int = 1000
    include_dirs: bool = False


def _name_ok(name: str, pat: str) -> bool:
    if not pat:
        return True
    if any(c in pat for c in "*?["):
        return fnmatch.fnmatch(name.lower(), pat.lower())
    return pat.lower() in name.lower()


def search(q: SearchQuery, cancel: threading.Event | None = None):
    """Generator of result dicts (streaming)."""
    exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in q.extensions}
    if q.file_type:
        exts |= TYPES.get(q.file_type, set())
    base_depth = len(Path(q.root).parts)
    n = 0
    for root, dirs, files in os.walk(q.root, onerror=lambda e: None):
        if cancel and cancel.is_set():
            return
        if len(Path(root).parts) - base_depth >= q.max_depth:
            dirs[:] = []
        entries = [(f, False) for f in files] + ([(d, True) for d in dirs] if q.include_dirs else [])
        for name, is_dir in entries:
            if not _name_ok(name, q.pattern):
                continue
            if exts and (is_dir or Path(name).suffix.lower() not in exts):
                continue
            p = os.path.join(root, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if not is_dir and ((q.min_size is not None and st.st_size < q.min_size) or (q.max_size is not None and st.st_size > q.max_size)):
                continue
            if (q.modified_after and st.st_mtime < q.modified_after) or (q.modified_before and st.st_mtime > q.modified_before):
                continue
            yield {"name": name, "path": p, "size": None if is_dir else st.st_size, "modified": st.st_mtime, "dir": is_dir}
            n += 1
            if n >= q.max_results:
                return


def list_dir(path: str) -> list[dict]:
    out = []
    with os.scandir(path) as it:
        for e in it:
            try:
                st = e.stat()
                out.append({"name": e.name, "path": e.path, "dir": e.is_dir(), "size": None if e.is_dir() else st.st_size, "modified": st.st_mtime})
            except OSError:
                continue
    return sorted(out, key=lambda r: (not r["dir"], r["name"].lower()))


# ------------- guarded mutations
class FileOpError(Exception):
    pass


def _protected(p: Path) -> bool:
    rp = p.resolve()
    if rp == Path(rp.anchor) or rp == Path.home().resolve():
        return True
    low = str(rp).lower().replace("\\", "/")
    return any(low.startswith(x) for x in ("c:/windows", "c:/program files", "/etc", "/usr", "/bin", "/boot", "/sys", "/proc"))


@dataclass
class Plan:
    action: str
    items: list[str]
    target: str | None = None
    total_files: int = 0
    total_bytes: int = 0


def plan(action: str, paths: list[str], target: str | None = None, new_name: str | None = None) -> Plan:
    if action not in ("delete", "move", "rename"):
        raise FileOpError(f"unknown action {action}")
    if not paths:
        raise FileOpError("nothing selected")
    items, files, size = [], 0, 0
    for s in paths:
        p = Path(s)
        if not p.exists():
            raise FileOpError(f"не найден: {s}")
        if _protected(p):
            raise FileOpError(f"защищённый путь: {s}")
        for root, _, fs in (os.walk(p) if p.is_dir() else [(str(p.parent), [], [p.name])]):
            for f in fs:
                files += 1
                try:
                    size += os.stat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        items.append(str(p))
    if action == "rename":
        if len(items) != 1 or not new_name or any(c in new_name for c in '/\\'):
            raise FileOpError("для переименования нужен один объект и корректное имя")
        target = str(Path(items[0]).with_name(new_name))
    if action == "move":
        if not target or not Path(target).is_dir():
            raise FileOpError("целевая папка не существует")
    if action in ("rename", "move"):
        for i in items:
            dest = Path(target) / Path(i).name if action == "move" else Path(target)
            if dest.exists():
                raise FileOpError(f"уже существует: {dest}")
    return Plan(action, items, target, files, size)


def execute(pl: Plan, confirm: bool = False) -> int:
    if confirm is not True:
        raise FileOpError("операция требует явного подтверждения")
    done = 0
    for i in pl.items:
        p = Path(i)
        if pl.action == "delete":
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        elif pl.action == "move":
            shutil.move(i, str(Path(pl.target) / p.name))
        else:
            p.rename(pl.target)
        done += 1
    return done


class Bookmarks:
    def __init__(self, db):
        self.db = db

    def add(self, path: str, title: str | None = None, group_id: int | None = None) -> int:
        pos = self.db.query("SELECT COALESCE(MAX(position),0)+1 p FROM bookmarks")[0]["p"]
        return self.db.execute("INSERT INTO bookmarks(path,title,group_id,position) VALUES(?,?,?,?)", (path, title or Path(path).name or path, group_id, pos)).lastrowid

    def remove(self, bid: int) -> None:
        self.db.execute("DELETE FROM bookmarks WHERE id=?", (bid,))

    def list(self):
        return self.db.query("SELECT b.*, g.name AS grp FROM bookmarks b LEFT JOIN user_groups g ON g.id=b.group_id ORDER BY b.position")

    def move(self, bid: int, delta: int) -> None:
        rows = [r["id"] for r in self.list()]
        i = rows.index(bid)
        j = i + delta
        if 0 <= j < len(rows):
            rows[i], rows[j] = rows[j], rows[i]
            for pos, rid in enumerate(rows):
                self.db.execute("UPDATE bookmarks SET position=? WHERE id=?", (pos, rid))

    def add_group(self, name: str) -> int:
        self.db.execute("INSERT OR IGNORE INTO user_groups(name,scope) VALUES(?, 'bookmarks')", (name,))
        return self.db.query("SELECT id FROM user_groups WHERE name=?", (name,))[0]["id"]

    def groups(self):
        return self.db.query("SELECT * FROM user_groups WHERE scope='bookmarks' ORDER BY name")

    def set_group(self, bid: int, gid: int | None) -> None:
        self.db.execute("UPDATE bookmarks SET group_id=? WHERE id=?", (gid, bid))
