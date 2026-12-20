import csv
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from nexus.core.database import Database

SRC_LAUNCH = "Журнал запусков NEXUS DESK (только запуски через приложение)"
SRC_METRIC = "Метрики мониторинга NEXUS DESK (пока приложение запущено)"


def period_range(kind: str, start: datetime | None = None, end: datetime | None = None) -> tuple[str, str]:
    e = end or datetime.now()
    days = {"day": 1, "week": 7, "month": 30, "quarter": 90}
    if kind == "custom":
        if not start:
            raise ValueError("custom period needs start")
        s = start
    else:
        s = e - timedelta(days=days[kind])
    return s.isoformat(timespec="seconds"), e.isoformat(timespec="seconds")


def _wrap(rows, source, confidence, note=""):
    return {"rows": rows, "source": source, "confidence": confidence, "note": note}


def top_apps(db: Database, rng, limit: int = 20):
    r = db.query("SELECT a.name, COUNT(*) n FROM application_launches l JOIN applications a ON a.id=l.application_id "
                 "WHERE l.launched_at BETWEEN ? AND ? GROUP BY a.id ORDER BY n DESC LIMIT ?", (*rng, limit))
    return _wrap([(x["name"], x["n"]) for x in r], SRC_LAUNCH, "высокая для запусков из NEXUS; запуски вне приложения не учитываются")


def by_category(db: Database, rng):
    r = db.query("SELECT COALESCE(c.name,'Без категории') cat, COUNT(*) n FROM application_launches l JOIN applications a ON a.id=l.application_id "
                 "LEFT JOIN application_categories c ON c.id=a.category_id WHERE l.launched_at BETWEEN ? AND ? GROUP BY cat ORDER BY n DESC", rng)
    return _wrap([(x["cat"], x["n"]) for x in r], SRC_LAUNCH, "высокая (в пределах журнала)")


def by_hour(db: Database, rng):
    r = db.query("SELECT CAST(strftime('%H', launched_at) AS INTEGER) h, COUNT(*) n FROM application_launches WHERE launched_at BETWEEN ? AND ? GROUP BY h", rng)
    d = {x["h"]: x["n"] for x in r}
    return _wrap([(h, d.get(h, 0)) for h in range(24)], SRC_LAUNCH, "высокая (в пределах журнала)")


def by_day(db: Database, rng):
    r = db.query("SELECT date(launched_at) d, COUNT(*) n FROM application_launches WHERE launched_at BETWEEN ? AND ? GROUP BY d ORDER BY d", rng)
    return _wrap([(x["d"], x["n"]) for x in r], SRC_LAUNCH, "высокая (в пределах журнала)")


def history(db: Database, rng, limit: int = 500):
    r = db.query("SELECT l.launched_at t, a.name FROM application_launches l JOIN applications a ON a.id=l.application_id "
                 "WHERE l.launched_at BETWEEN ? AND ? ORDER BY l.id DESC LIMIT ?", (*rng, limit))
    return _wrap([(x["t"], x["name"]) for x in r], SRC_LAUNCH, "высокая (в пределах журнала)")


def load_dynamics(db: Database, rng, metric: str = "cpu"):
    r = db.query("SELECT substr(ts,1,13) hr, AVG(value) v, COUNT(*) n FROM system_metrics WHERE metric=? AND ts BETWEEN ? AND ? GROUP BY hr ORDER BY hr", (metric, *rng))
    cov = sum(x["n"] for x in r)
    return _wrap([(x["hr"], round(x["v"], 1)) for x in r], SRC_METRIC,
                 "средняя: данные есть только за время работы NEXUS DESK" if cov else "нет данных за период", f"точек: {cov}")


def export(db: Database, kind: str, path: Path, fmt: str, rng) -> Path:
    fn = {"top_apps": top_apps, "category": by_category, "hour": by_hour, "day": by_day, "history": history, "load": load_dynamics}[kind]
    rep = fn(db, rng)
    path = Path(path)
    if fmt == "json":
        path.write_text(json.dumps({"source": rep["source"], "confidence": rep["confidence"], "period": rng, "rows": rep["rows"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "csv":
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["key", "value"])
            w.writerows(rep["rows"])
    else:
        raise ValueError(fmt)
    db.log_activity(f"export {kind} {fmt}", "ok", "analytics")
    return path


def clear_history(db: Database, what: str = "all") -> None:
    if what in ("all", "launches"):
        db.execute("DELETE FROM application_launches")
    if what in ("all", "metrics"):
        db.execute("DELETE FROM system_metrics")
    db.log_activity(f"clear history ({what})", "ok", "analytics")
