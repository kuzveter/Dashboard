"""Periodic job scheduler (spec 2.0 §23). Jobs run off the GUI thread through AppContext.workers;
schedule state survives restarts via the settings table. Missed jobs run once on the next tick."""
import json
import logging
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer

log = logging.getLogger("nexus.scheduler")
STATE_KEY = "scheduler_state"
MIN_INTERVAL_S = 5


class Scheduler(QObject):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._jobs: dict[str, dict] = {}  # name -> {fn, interval_s, daily, enabled, next_run, persist}
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.run_due)
        self._restore()

    # ---------- registration
    def add_job(self, name: str, fn, *, interval_s=None, daily=None, enabled=True, persist=False):
        """interval_s (recurrence) or daily 'HH:MM' (fixed time). persist stores the schedule
        (not the callable) so next_run survives restarts."""
        if interval_s is None and daily is None:
            raise ValueError("job needs interval_s or daily")
        if interval_s is not None and interval_s < MIN_INTERVAL_S:
            raise ValueError(f"interval too small, minimum {MIN_INTERVAL_S}s")
        prev = self._jobs.get(name)
        job = {"fn": fn, "interval_s": interval_s, "daily": daily, "enabled": bool(enabled),
               "next_run": prev["next_run"] if prev else None, "persist": bool(persist)}
        if job["next_run"] is None:
            job["next_run"] = self._next_run(job, datetime.now())
        self._jobs[name] = job
        if job["persist"]:
            self._persist()
        return job["next_run"]

    def remove_job(self, name: str) -> None:
        job = self._jobs.pop(name, None)
        if job and job["persist"]:
            self._persist()

    def enable(self, name: str, enabled: bool) -> None:
        job = self._jobs.get(name)
        if not job:
            raise KeyError(name)
        job["enabled"] = bool(enabled)
        if enabled:
            job["next_run"] = self._next_run(job, datetime.now())
        if job["persist"]:
            self._persist()

    def jobs(self) -> list[dict]:
        return [{"name": n, **{k: v for k, v in j.items() if k != "fn"}} for n, j in self._jobs.items()]

    def next_run(self, name: str):
        job = self._jobs.get(name)
        return job["next_run"] if job else None

    # ---------- execution
    def run_due(self) -> None:
        """Runs every due enabled job. Public so tests can drive it without an event loop."""
        now = datetime.now()
        for name, job in list(self._jobs.items()):
            if not job["enabled"] or job["fn"] is None or job["next_run"] is None:
                continue
            if job["next_run"] > now:
                continue
            job["next_run"] = self._next_run(job, now)
            log.info("scheduler job %s due", name)
            self.ctx.workers.submit(job["fn"])
            if job["persist"]:
                self._persist()

    # ---------- lifecycle
    def start(self) -> str:
        self._timer.start()
        return "таймер 1с"

    def shutdown(self) -> None:
        self._timer.stop()
        self._persist()

    # ---------- internals
    def _next_run(self, job: dict, now: datetime) -> datetime:
        if job["daily"]:
            t = datetime.strptime(job["daily"], "%H:%M").time()
            nxt = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            return nxt
        return now + timedelta(seconds=job["interval_s"])

    def _restore(self) -> None:
        try:
            raw = self.ctx.db.get_setting(STATE_KEY)
            if not raw:
                return
            for row in json.loads(raw):
                nxt = row.get("next_run")
                self._jobs[row["name"]] = {
                    "fn": None, "interval_s": row.get("interval_s"), "daily": row.get("daily"),
                    "enabled": bool(row.get("enabled", True)), "persist": True,
                    "next_run": datetime.fromisoformat(nxt) if isinstance(nxt, str) and nxt else None,
                }
        except Exception:
            log.exception("scheduler state restore failed")

    def _persist(self) -> None:
        rows = [{"name": n, "interval_s": j["interval_s"], "daily": j["daily"], "enabled": j["enabled"],
                 "next_run": j["next_run"].isoformat(timespec="seconds") if j["next_run"] else None}
                for n, j in self._jobs.items() if j["persist"]]
        self.ctx.db.set_setting(STATE_KEY, json.dumps(rows, ensure_ascii=False))
