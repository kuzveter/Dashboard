import logging
import os
from datetime import datetime, timedelta

from nexus.adapters import platform_utils as pu
from nexus.core.database import Database, now
from nexus.modules.application_hub.discovery import CATEGORIES, FoundApp, categorize

log = logging.getLogger("nexus.apps")


class AppStore:
    def __init__(self, db: Database, config):
        self.db, self.config = db, config
        for c in CATEGORIES:
            db.execute("INSERT OR IGNORE INTO application_categories(name) VALUES(?)", (c,))

    def categories(self):
        return self.db.query("SELECT * FROM application_categories ORDER BY id")

    def add_category(self, name: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO application_categories(name) VALUES(?)", (name.strip(),))

    def rename_category(self, cid: int, name: str) -> None:
        self.db.execute("UPDATE application_categories SET name=? WHERE id=?", (name.strip(), cid))

    def delete_category(self, cid: int) -> None:
        self.db.execute("DELETE FROM application_categories WHERE id=?", (cid,))

    def sync(self, found: list[FoundApp]) -> dict:
        cats = {r["name"]: r["id"] for r in self.categories()}
        added = 0
        seen = set()
        for a in found:
            seen.add(a.identifier)
            ex = self.db.query("SELECT id FROM applications WHERE identifier=?", (a.identifier,))
            avail = 1 if (a.path is None or os.path.exists(a.path)) else 0
            if ex:   # keep user's category/favorite
                self.db.execute("UPDATE applications SET name=?, path=?, source=?, available=? WHERE id=?", (a.name, a.path, a.source, avail, ex[0]["id"]))
            else:
                cid = cats.get(categorize(a.name, a.path))
                self.db.execute("INSERT INTO applications(name,path,source,identifier,category_id,available,discovered_at) VALUES(?,?,?,?,?,?,?)",
                                (a.name, a.path, a.source, a.identifier, cid, avail, now()))
                added += 1
        missing = 0
        for r in self.db.query("SELECT id,identifier FROM applications WHERE available=1"):
            if r["identifier"] not in seen:
                self.db.execute("UPDATE applications SET available=0 WHERE id=?", (r["id"],))
                missing += 1
        return {"found": len(found), "added": added, "marked_unavailable": missing}

    def list(self, search: str = "", category_id: int | None = None, favorites: bool = False, group_id: int | None = None, sort: str = "name"):
        sql = ("SELECT a.*, c.name AS category, g.name AS grp, "
               "(SELECT COUNT(*) FROM application_launches l WHERE l.application_id=a.id) AS launches, "
               "(SELECT MAX(launched_at) FROM application_launches l WHERE l.application_id=a.id) AS last_used "
               "FROM applications a LEFT JOIN application_categories c ON c.id=a.category_id LEFT JOIN user_groups g ON g.id=a.group_id WHERE 1=1")
        p: list = []
        if search:
            # nlower — Unicode-регистронезависимость (кириллица): «калькулятор» finds «Калькулятор»
            sql += " AND nlower(a.name) LIKE nlower(?)"; p.append(f"%{search}%")
        if category_id:
            sql += " AND a.category_id=?"; p.append(category_id)
        if favorites:
            sql += " AND a.favorite=1"
        if group_id:
            sql += " AND a.group_id=?"; p.append(group_id)
        order = {"name": "a.name COLLATE NOCASE", "launches": "launches DESC, a.name", "last": "last_used DESC, a.name", "category": "category, a.name"}[sort]
        return self.db.query(sql + " ORDER BY " + order, p)

    def set_favorite(self, app_id: int, fav: bool) -> None:
        self.db.execute("UPDATE applications SET favorite=? WHERE id=?", (int(fav), app_id))

    def set_category(self, app_id: int, cid: int | None) -> None:
        self.db.execute("UPDATE applications SET category_id=? WHERE id=?", (cid, app_id))

    def groups(self):
        return self.db.query("SELECT * FROM user_groups WHERE scope='apps' ORDER BY name")

    def add_group(self, name: str) -> int:
        self.db.execute("INSERT OR IGNORE INTO user_groups(name,scope) VALUES(?, 'apps')", (name.strip(),))
        return self.db.query("SELECT id FROM user_groups WHERE name=?", (name.strip(),))[0]["id"]

    def set_group(self, app_id: int, gid: int | None) -> None:
        self.db.execute("UPDATE applications SET group_id=? WHERE id=?", (gid, app_id))

    def launch(self, app_id: int, source: str = "app-hub") -> str:
        r = self.db.query("SELECT * FROM applications WHERE id=?", (app_id,))
        if not r:
            raise KeyError(app_id)
        a = r[0]
        ident = a["identifier"] or ""
        if ident.startswith("uwp:") and "!" in ident:
            # UWP/MSIX: no exe path; launch via shell:AppsFolder AUMID (NEX-3)
            pu.launch(f"shell:AppsFolder\\{ident[4:]}")
            if self.config.get("launch_history_enabled") and self.config.get("analytics_enabled"):
                self.db.execute("INSERT INTO application_launches(application_id,launched_at) VALUES(?,?)", (app_id, now()))
            self.db.log_activity(f"launch {a['name']}", "ok", source)
            return a["name"]
        if not a["path"] or not os.path.exists(a["path"]):
            self.db.execute("UPDATE applications SET available=0 WHERE id=?", (app_id,)) if a["path"] else None
            raise pu.Unavailable("Для этой записи нет запускаемого пути (UWP/реестр без пути) или файл отсутствует")
        pu.launch(a["path"])
        if self.config.get("launch_history_enabled") and self.config.get("analytics_enabled"):
            self.db.execute("INSERT INTO application_launches(application_id,launched_at) VALUES(?,?)", (app_id, now()))
        self.db.log_activity(f"launch {a['name']}", "ok", source)
        return a["name"]

    def reveal(self, app_id: int) -> None:
        a = self.db.query("SELECT path FROM applications WHERE id=?", (app_id,))[0]
        if not a["path"]:
            raise pu.Unavailable("путь неизвестен")
        pu.reveal(a["path"])

    def recent(self, limit: int = 8):
        return self.db.query("SELECT a.name, MAX(l.launched_at) t FROM application_launches l JOIN applications a ON a.id=l.application_id "
                             "GROUP BY a.id ORDER BY t DESC LIMIT ?", (limit,))
