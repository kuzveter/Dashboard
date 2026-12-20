"""Background sampler: one daemon thread, controlled interval, clean stop."""
import logging
import threading
import time

from PySide6.QtCore import QObject, Signal

from nexus.adapters import gpu as gpu_adapter
from nexus.adapters import system as sysinfo
from nexus.modules.system_intelligence.engine import IntelligenceEngine
from nexus.modules.system_monitor.processes import ProcessTable
from nexus.modules.system_monitor.store import MetricsStore

import collections
import psutil

log = logging.getLogger("nexus.monitor")
PERSIST_EVERY_S = 10
PROC_EVERY = 5
GPU_EVERY = 3


class MonitorService(QObject):
    sample_ready = Signal(object)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.store = MetricsStore(ctx.db)
        self.engine = IntelligenceEngine()
        self.procs = ProcessTable()
        self.net, self.dio = sysinfo.NetSampler(), sysinfo.DiskIoSampler()
        self.live = collections.deque(maxlen=120)
        self.latest: dict | None = None
        self.latest_procs: list[dict] = []
        self.findings: dict = {}
        self.latest_gpu: dict = {"available": False, "reason": "ещё не опрошено", "gpus": []}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._acc: dict[str, list[float]] = {}
        self._last_persist = time.time()
        self._last_prune = 0.0
        self._tick = 0
        ctx.bus.subscribe("app_error", self._on_app_error)

    def _on_app_error(self, payload):
        self.engine.record_app_error(time.time())

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        psutil.cpu_percent(percpu=True)  # prime
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="nexus-monitor", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> bool:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    def _loop(self):
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.sample_once()
            except Exception:
                log.exception("sampling failed")
                self.ctx.bus.publish("app_error", "monitor")
            interval = max(0.25, int(self.ctx.config.get("monitor_interval_ms") or 1000) / 1000)
            self._stop.wait(max(0.05, interval - (time.monotonic() - t0)))

    def sample_once(self) -> dict:
        self._tick += 1
        ts = time.time()
        cores = psutil.cpu_percent(percpu=True)
        cpu = sum(cores) / len(cores) if cores else None
        mem = sysinfo.memory()
        net, dio = self.net.sample(), self.dio.sample()
        if self._tick % GPU_EVERY == 1:
            self.latest_gpu = gpu_adapter.read_gpus()
        g = self.latest_gpu["gpus"][0] if self.latest_gpu["available"] else None
        procs = None
        if self._tick % PROC_EVERY == 1:
            procs = self.procs.snapshot(set(self.ctx.config.get("monitor_exclusions") or []))
            self.latest_procs = procs
        disks = sysinfo.disks() if self._tick % PROC_EVERY == 1 else (self.latest or {}).get("disks")
        s = {"ts": ts, "cpu": cpu, "cores": cores, "freq": sysinfo.cpu_freq(), "ram": mem["percent"], "mem": mem,
             "swap": mem["swap_percent"], "net_down": net["down"], "net_up": net["up"], "net": net,
             "disk_read": dio["read"], "disk_write": dio["write"],
             "gpu_util": g["util"] if g else None, "gpu_mem": (g["mem_used_mb"] / g["mem_total_mb"] * 100) if g and g.get("mem_total_mb") else None,
             "gpu_temp": g["temp_c"] if g else None, "disks": disks, "procs": procs}
        self.latest = s
        self.live.append(s)
        self._persist(s)
        for f in self.engine.feed(s):
            self.findings[f.key] = f
            self.ctx.notifier.add("critical" if f.severity == "critical" else "warning", f.title,
                                  "\n".join([f"Обнаружено: {f.detected_at}", *f.evidence, f"Достоверность: {f.confidence} ({'факт' if f.kind == 'fact' else 'предположение'})"]),
                                  f.check, dedupe_key=f.key)
        self.sample_ready.emit(s)
        return s

    METRICS = ("cpu", "ram", "swap", "net_down", "net_up", "disk_read", "disk_write", "gpu_util", "gpu_mem", "gpu_temp")

    def _persist(self, s):
        if not self.ctx.config.get("analytics_enabled"):
            return
        for k in self.METRICS:
            if s.get(k) is not None:
                self._acc.setdefault(k, []).append(s[k])
        if s["ts"] - self._last_persist >= PERSIST_EVERY_S:
            self.store.add(s["ts"], {k: sum(v) / len(v) for k, v in self._acc.items() if v})
            self._acc.clear()
            self._last_persist = s["ts"]
        if s["ts"] - self._last_prune > 3600:
            self._last_prune = s["ts"]
            days = max(1, int(self.ctx.config.get("history_days") or 30))
            self.store.prune(max_days=days, max_rows=int(self.ctx.config.get("history_limit_mb") or 200) * 2500)
