import os

from nexus.core.database import Database, now
from nexus.modules.ai_center import detector


class AiStore:
    def __init__(self, db: Database, config):
        self.db, self.config = db, config

    def refresh_tools(self, read_versions: bool = True) -> int:
        tools = detector.detect_tools(self.config.get("ai_extra_dirs") or [], read_versions)
        with self.db._lock, self.db.conn:
            self.db.conn.execute("DELETE FROM ai_tools")
            for t in tools:
                self.db.conn.execute("INSERT INTO ai_tools(name,version,path,kind,source,status,detected_at) VALUES(?,?,?,?,?,?,?)",
                                     (t["name"], t["version"], t["path"], f"{t['kind']}|{t['purpose']}|{int(t['launchable'])}", t["source"], t["status"], now()))
        return len(tools)

    def tools(self) -> list[dict]:
        out = []
        for r in self.db.query("SELECT * FROM ai_tools ORDER BY name"):
            kind, purpose, launch = (r["kind"].split("|") + ["", "", "0"])[:3]
            out.append({**dict(r), "kind": kind, "purpose": purpose, "launchable": launch == "1"})
        return out

    def refresh_models(self, cancel=None) -> int:
        dirs = list(self.config.get("model_dirs") or []) + detector.default_model_dirs()
        models = detector.scan_models(list(dict.fromkeys(dirs)), cancel=cancel) + detector.ollama_models()
        seen = set()
        with self.db._lock, self.db.conn:
            for m in models:
                seen.add(m["path"])
                self.db.conn.execute(
                    "INSERT INTO ai_models(name,format,path,size_bytes,file_count,quantization,engine) VALUES(?,?,?,?,?,?,?) "
                    "ON CONFLICT(path) DO UPDATE SET name=excluded.name,format=excluded.format,size_bytes=excluded.size_bytes,"
                    "file_count=excluded.file_count,quantization=excluded.quantization,engine=excluded.engine",
                    (m["name"], m["format"], m["path"], m["size"], m["files"], m["quant"], m["engine"]))
            for r in self.db.conn.execute("SELECT id,path FROM ai_models").fetchall():
                if r["path"] not in seen:     # vanished from disk
                    self.db.conn.execute("DELETE FROM ai_models WHERE id=?", (r["id"],))
        return len(models)

    def models(self):
        return self.db.query("SELECT * FROM ai_models ORDER BY name COLLATE NOCASE")

    # AI workspace
    def projects(self):
        return self.db.query("SELECT p.*, m.name AS model, t.name AS tool FROM ai_projects p LEFT JOIN ai_models m ON m.id=p.model_id "
                             "LEFT JOIN ai_tools t ON t.id=p.tool_id ORDER BY p.name COLLATE NOCASE")

    def add_project(self, name, work_path="", model_id=None, tool_id=None, notes="", state="active") -> int:
        pid = self.db.execute("INSERT INTO ai_projects(name,work_path,model_id,tool_id,notes,state) VALUES(?,?,?,?,?,?)",
                              (name, work_path, model_id, tool_id, notes, state)).lastrowid
        self.db.log_activity(f"ai_project:{pid} created", "ok", "ai_center")
        return pid

    def update_project(self, pid, **f) -> None:
        allowed = {"name", "work_path", "model_id", "tool_id", "notes", "state"}
        for k, v in f.items():
            if k not in allowed:
                raise ValueError(k)
            self.db.execute(f"UPDATE ai_projects SET {k}=? WHERE id=?", (v, pid))
        self.db.log_activity(f"ai_project:{pid} updated {','.join(f)}", "ok", "ai_center")

    def delete_project(self, pid) -> None:
        self.db.execute("DELETE FROM ai_projects WHERE id=?", (pid,))
        self.db.log_activity(f"ai_project:{pid} deleted", "ok", "ai_center")

    def project_history(self, pid):
        return self.db.query("SELECT ts,action,result FROM activity_log WHERE action LIKE ? ORDER BY id DESC LIMIT 100", (f"ai_project:{pid} %",))
