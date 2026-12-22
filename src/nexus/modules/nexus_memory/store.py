"""NEXUS MEMORY — local knowledge base (spec 3.0 §6.17; plan increment 2 Task 1).
All data stays in the NEXUS SQLite DB; nothing leaves the machine."""
import logging
from datetime import datetime

log = logging.getLogger("nexus.memory")

KINDS = ("note", "app", "project", "ai_model", "error", "fix", "indexed_file")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class KnowledgeStore:
    def __init__(self, db):
        self.db = db

    # ---- items
    def add_item(self, kind: str, title: str, detail: str = "", ref: str = "", path: str = "", source: str = "user") -> int:
        if kind not in KINDS:
            raise ValueError(f"unknown knowledge kind: {kind}")
        now = _now()
        with self.db._lock, self.db.conn:
            cur = self.db.conn.execute(
                "INSERT INTO knowledge_items(kind,title,detail,ref,path,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (kind, title, detail, ref, path, source, now, now))
            return cur.lastrowid

    def update_item(self, item_id: int, title: str | None = None, detail: str | None = None, note: str | None = None, path: str | None = None) -> None:
        changes = []
        fields = []
        params: list = []
        for col, val in (("title", title), ("detail", detail), ("note", note), ("path", path)):
            if val is not None:
                fields.append(f"{col}=?")
                params.append(val)
                changes.append(f"{col}: {str(val)[:80]}")
        if not fields:
            return
        fields.append("updated_at=?")
        params.append(_now())
        params.append(item_id)
        with self.db._lock, self.db.conn:
            cur = self.db.conn.execute(
                f"UPDATE knowledge_items SET {', '.join(fields)} WHERE id=?", params)
            if cur.rowcount:
                self.db.conn.execute("INSERT INTO knowledge_changes(item_id,ts,what) VALUES(?,?,?)",
                                     (item_id, _now(), "; ".join(changes)))

    def delete_item(self, item_id: int) -> None:
        self.db.execute("DELETE FROM knowledge_items WHERE id=?", (item_id,))

    def set_note(self, item_id: int, note: str) -> None:
        self.update_item(item_id, note=note)

    def item(self, item_id: int) -> dict | None:
        rows = self.db.query("SELECT * FROM knowledge_items WHERE id=?", (item_id,))
        if not rows:
            return None
        it = dict(rows[0])
        it["tags"] = [r["name"] for r in self.db.query(
            "SELECT t.name FROM knowledge_tags t JOIN knowledge_item_tags it ON it.tag_id=t.id WHERE it.item_id=? ORDER BY t.name", (item_id,))]
        it["links"] = [dict(r) for r in self.db.query(
            "SELECT l.id, l.to_item AS to_id, l.kind, i.title AS to_title FROM knowledge_links l JOIN knowledge_items i ON i.id=l.to_item WHERE l.from_item=?", (item_id,))]
        it["changes"] = [dict(r) for r in self.db.query(
            "SELECT ts, what FROM knowledge_changes WHERE item_id=? ORDER BY id DESC", (item_id,))]
        return it

    def items(self, search: str = "", kind: str = "", tag: str = "", limit: int = 300) -> list[dict]:
        # теги подтягиваются субзапросом (GROUP_CONCAT) — убирает N+1 при отображении списка
        sql = ("SELECT i.*, (SELECT GROUP_CONCAT(t2.name, ', ') FROM knowledge_item_tags it2 "
               "JOIN knowledge_tags t2 ON t2.id=it2.tag_id WHERE it2.item_id = i.id) AS tags "
               "FROM knowledge_items i "
               "LEFT JOIN knowledge_item_tags it ON it.item_id=i.id "
               "LEFT JOIN knowledge_tags t ON t.id=it.tag_id WHERE 1=1")
        params: list = []
        if search:
            # nlower() — Unicode-регистронезависимость (кириллица), ESCAPE сохраняет экранирование — cleanup
            sql += " AND (nlower(i.title) LIKE nlower(?) ESCAPE '\\' OR nlower(i.detail) LIKE nlower(?) ESCAPE '\\' OR nlower(i.note) LIKE nlower(?) ESCAPE '\\')"
            esc = "%" + search.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
            params += [esc, esc, esc]
        if kind:
            sql += " AND i.kind=?"
            params.append(kind)
        if tag:
            sql += " AND t.name=?"
            params.append(tag)
        sql += " GROUP BY i.id ORDER BY i.updated_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self.db.query(sql, params)]

    def find_by_ref(self, ref: str) -> dict | None:
        rows = self.db.query("SELECT * FROM knowledge_items WHERE ref=?", (ref,))
        return dict(rows[0]) if rows else None

    def counts(self) -> dict:
        rows = self.db.query("SELECT kind, COUNT(*) AS n FROM knowledge_items GROUP BY kind")
        return {r["kind"]: r["n"] for r in rows}

    # ---- tags
    def set_tags(self, item_id: int, tags: list[str]) -> None:
        clean = sorted({t.strip().lower() for t in tags if t.strip()})
        with self.db._lock, self.db.conn:
            self.db.conn.execute("DELETE FROM knowledge_item_tags WHERE item_id=?", (item_id,))
            for name in clean:
                row = self.db.conn.execute("SELECT id FROM knowledge_tags WHERE name=?", (name,)).fetchone()
                tid = row["id"] if row else self.db.conn.execute(
                    "INSERT INTO knowledge_tags(name) VALUES(?)", (name,)).lastrowid
                self.db.conn.execute(
                    "INSERT OR IGNORE INTO knowledge_item_tags(item_id,tag_id) VALUES(?,?)", (item_id, tid))
            # осиротевшие теги (не используются ни одной записью) не копятся бесконечно — cleanup
            self.db.conn.execute("DELETE FROM knowledge_tags WHERE id NOT IN (SELECT tag_id FROM knowledge_item_tags)")

    def tags(self) -> list[dict]:
        return [dict(r) for r in self.db.query(
            "SELECT t.name, COUNT(it.item_id) AS n FROM knowledge_tags t "
            "JOIN knowledge_item_tags it ON it.tag_id=t.id GROUP BY t.name ORDER BY t.name")]

    # ---- links
    def link(self, from_id: int, to_id: int, kind: str = "related") -> None:
        if from_id == to_id:
            raise ValueError("self-link is not allowed")
        # проверка существования + защита от дублей + вставка — в одной транзакции (атомарно)
        with self.db._lock, self.db.conn:
            for iid in (from_id, to_id):
                if not self.db.conn.execute("SELECT id FROM knowledge_items WHERE id=?", (iid,)).fetchone():
                    raise ValueError(f"item {iid} not found")
            if self.db.conn.execute("SELECT id FROM knowledge_links WHERE from_item=? AND to_item=? AND kind=?",
                                    (from_id, to_id, kind)).fetchone():
                return
            self.db.conn.execute("INSERT INTO knowledge_links(from_item,to_item,kind) VALUES(?,?,?)", (from_id, to_id, kind))

    def unlink(self, link_id: int) -> None:
        self.db.execute("DELETE FROM knowledge_links WHERE id=?", (link_id,))

    # ---- history / export / clear
    def history(self, item_id: int) -> list[dict]:
        return [dict(r) for r in self.db.query(
            "SELECT ts, what FROM knowledge_changes WHERE item_id=? ORDER BY id DESC", (item_id,))]

    def export_json(self) -> dict:
        items = []
        for it in self.items(limit=100000):
            full = self.item(it["id"])
            items.append({k: full[k] for k in ("id", "kind", "title", "detail", "ref", "path", "note", "source", "created_at", "updated_at")}
                         | {"tags": full["tags"], "links": full["links"]})
        return {"exported_at": _now(), "items": items, "tags": self.tags()}

    def clear(self) -> int:
        n = len(self.items(limit=100000))
        with self.db._lock, self.db.conn:
            self.db.conn.execute("DELETE FROM knowledge_links")
            self.db.conn.execute("DELETE FROM knowledge_item_tags")
            self.db.conn.execute("DELETE FROM knowledge_changes")
            self.db.conn.execute("DELETE FROM knowledge_items")
            self.db.conn.execute("DELETE FROM knowledge_tags WHERE id NOT IN (SELECT tag_id FROM knowledge_item_tags)")
        return n
