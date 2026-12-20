import json
import os
from pathlib import Path

from nexus.adapters import platform_utils as pu
from nexus.core.database import Database
from nexus.modules.project_station import scanner


class ProjectStore:
    def __init__(self, db: Database, config):
        self.db, self.config = db, config

    def refresh(self, roots=None, cancel=None) -> dict:
        """Heavy: call from a worker thread."""
        roots = roots if roots is not None else (self.config.get("project_roots") or [])
        excluded = {r["path"] for r in self.db.query("SELECT path FROM projects WHERE excluded=1")} | set(self.config.get("project_excluded_paths") or [])
        det = scanner.scan(roots, excluded, cancel=cancel)
        added = 0
        for d in det:
            added += self._upsert(d.path, d.name, d.techs, d.type, d.components)
        return {"detected": len(det), "added": added}

    def _upsert(self, path, name, techs, ptype, components) -> int:
        stats = scanner.project_stats(path)
        git = scanner.git_status(path)
        ex = self.db.query("SELECT id FROM projects WHERE path=?", (path,))
        if ex:
            pid, added = ex[0]["id"], 0
            self.db.execute("UPDATE projects SET name=?, type=?, last_modified=?, state='detected' WHERE id=?", (name, ptype, stats["last_modified"], pid))
        else:
            pid = self.db.execute("INSERT INTO projects(name,path,type,last_modified,state) VALUES(?,?,?,?, 'detected')", (name, path, ptype, stats["last_modified"])).lastrowid
            added = 1
        meta = {"techs": json.dumps(techs), "components": json.dumps(components), "files": stats["files"], "size": stats["size"],
                "approx": int(stats["approx"]), "git": json.dumps(git) if git else ""}
        for k, v in meta.items():
            self.db.execute("INSERT INTO project_metadata(project_id,key,value) VALUES(?,?,?) ON CONFLICT(project_id,key) DO UPDATE SET value=excluded.value", (pid, k, str(v)))
        return added

    def add_manual(self, path: str) -> int:
        p = Path(path)
        if not p.is_dir():
            raise FileNotFoundError(path)
        techs = scanner.detect_techs(p)
        self._upsert(str(p), p.name, techs, scanner.primary_type(techs), [])
        pid = self.db.query("SELECT id FROM projects WHERE path=?", (str(p),))[0]["id"]
        self.db.execute("UPDATE projects SET state='manual' WHERE id=?", (pid,))
        return pid

    def list(self, search: str = "", favorites: bool = False, include_excluded: bool = False):
        sql, p = "SELECT * FROM projects WHERE 1=1", []
        if not include_excluded:
            sql += " AND excluded=0"
        if favorites:
            sql += " AND favorite=1"
        if search:
            sql += " AND (name LIKE ? OR path LIKE ?)"; p += [f"%{search}%"] * 2
        rows = self.db.query(sql + " ORDER BY favorite DESC, name COLLATE NOCASE", p)
        return [self._card(r) for r in rows]

    def _card(self, r) -> dict:
        meta = {m["key"]: m["value"] for m in self.db.query("SELECT key,value FROM project_metadata WHERE project_id=?", (r["id"],))}
        d = dict(r)
        d["techs"] = json.loads(meta.get("techs", "[]"))
        d["components"] = json.loads(meta.get("components", "[]"))
        d["files"], d["size"], d["approx"] = int(meta.get("files", 0)), int(meta.get("size", 0)), meta.get("approx") == "1"
        d["git"] = json.loads(meta["git"]) if meta.get("git") else None
        if not os.path.isdir(r["path"]):
            d["state"] = "unavailable"
        return d

    def set_favorite(self, pid, fav): self.db.execute("UPDATE projects SET favorite=? WHERE id=?", (int(fav), pid))
    def set_excluded(self, pid, ex): self.db.execute("UPDATE projects SET excluded=? WHERE id=?", (int(ex), pid))
    def set_note(self, pid, note): self.db.execute("UPDATE projects SET note=? WHERE id=?", (note, pid))
    def remove(self, pid): self.db.execute("DELETE FROM projects WHERE id=?", (pid,))   # files untouched

    def recent(self, limit=6):
        return self.db.query("SELECT name,path,last_modified FROM projects WHERE excluded=0 ORDER BY last_modified DESC LIMIT ?", (limit,))

    # actions
    def open_folder(self, path): pu.open_path(path)
    def open_vscode(self, path): pu.open_vscode(path)
    def open_terminal(self, path): pu.open_terminal(path)
    def open_git(self, path): pu.open_git_tool(path)
