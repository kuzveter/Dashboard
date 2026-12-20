import time
from datetime import datetime, timedelta

from nexus.core.database import Database


class MetricsStore:
    """system_metrics persistence with retention by age and row cap."""

    def __init__(self, db: Database):
        self.db = db

    def add(self, ts: float, values: dict[str, float | None]) -> None:
        stamp = datetime.fromtimestamp(ts).isoformat(timespec="seconds")
        rows = [(stamp, k, float(v)) for k, v in values.items() if v is not None]
        if rows:
            with self.db._lock, self.db.conn:
                self.db.conn.executemany("INSERT INTO system_metrics(ts,metric,value) VALUES(?,?,?)", rows)

    def history(self, metric: str, seconds: int, max_points: int = 300) -> list[tuple[float, float]]:
        since = datetime.fromtimestamp(time.time() - seconds).isoformat(timespec="seconds")
        rows = self.db.query("SELECT ts,value FROM system_metrics WHERE metric=? AND ts>=? ORDER BY ts", (metric, since))
        pts = [(datetime.fromisoformat(r["ts"]).timestamp(), r["value"]) for r in rows]
        if len(pts) <= max_points:
            return pts
        step = len(pts) / max_points
        out = []
        for i in range(max_points):
            chunk = pts[int(i * step):int((i + 1) * step)] or [pts[-1]]
            out.append((chunk[0][0], sum(v for _, v in chunk) / len(chunk)))
        return out

    def prune(self, max_days: int = 30, max_rows: int = 500_000) -> int:
        cutoff = (datetime.now() - timedelta(days=max_days)).isoformat(timespec="seconds")
        n = self.db.execute("DELETE FROM system_metrics WHERE ts<?", (cutoff,)).rowcount
        total = self.db.query("SELECT COUNT(*) c FROM system_metrics")[0]["c"]
        if total > max_rows:
            n += self.db.execute("DELETE FROM system_metrics WHERE id IN (SELECT id FROM system_metrics ORDER BY id LIMIT ?)", (total - max_rows,)).rowcount
        return n

    def count(self) -> int:
        return self.db.query("SELECT COUNT(*) c FROM system_metrics")[0]["c"]
