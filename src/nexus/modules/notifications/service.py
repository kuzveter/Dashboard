import time

from nexus.core.database import Database, now

CATEGORIES = {"info": "Информационные", "system": "Системные", "warning": "Предупреждения",
              "critical": "Критические", "app_error": "Ошибки приложения"}


class NotificationService:
    def __init__(self, db: Database, config, bus=None):
        self.db, self.config, self.bus = db, config, bus
        self._last: dict[str, float] = {}

    def add(self, category: str, title: str, body: str = "", action: str = "", dedupe_key: str | None = None,
            cooldown_s: float = 1800) -> int | None:
        if category not in CATEGORIES:
            raise ValueError(f"unknown category {category}")
        if category in (self.config.get("notifications_muted") or []):
            return None
        if dedupe_key:
            t = time.monotonic()
            if t - self._last.get(dedupe_key, -1e18) < cooldown_s:
                return None
            self._last[dedupe_key] = t
        cur = self.db.execute("INSERT INTO notifications(ts,category,title,body,action,dedupe_key) VALUES(?,?,?,?,?,?)",
                              (now(), category, title, body, action, dedupe_key))
        if self.bus:
            self.bus.publish("notification", {"id": cur.lastrowid, "category": category, "title": title})
        return cur.lastrowid

    def list(self, limit: int = 200, category: str | None = None):
        if category:
            return self.db.query("SELECT * FROM notifications WHERE category=? ORDER BY id DESC LIMIT ?", (category, limit))
        return self.db.query("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))

    def unread(self) -> int:
        return self.db.query("SELECT COUNT(*) c FROM notifications WHERE read=0")[0]["c"]

    def mark_all_read(self) -> None:
        self.db.execute("UPDATE notifications SET read=1")

    def clear(self) -> None:
        self.db.execute("DELETE FROM notifications")
        self._last.clear()
