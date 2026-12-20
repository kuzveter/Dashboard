"""Hardware Center service (spec 2.0 Module 10): aggregate real hardware sources into one
snapshot and keep a user-controlled audit history in hardware_devices."""
import json
import logging
from datetime import datetime

from nexus.adapters.hardware import queries as hq
from nexus.adapters.system import cpu_freq, cpu_static, disks, interfaces, memory
from nexus.adapters.gpu import read_gpus

log = logging.getLogger("nexus.hardware_center")


def snapshot() -> dict:
    freq = cpu_freq() or {}
    return {
        "cpu": {**cpu_static(), "freq_current": freq.get("current"), "freq_max": freq.get("max")},
        "gpu": read_gpus(),
        "ram": memory(),
        "memory_modules": hq.memory_modules(),
        "volumes": disks(),
        "disk_drives": hq.disk_drives(),
        "board": hq.bios_board(),
        "monitors": hq.monitors(),
        "audio": hq.audio_endpoints(),
        "printers": hq.printers(),
        "network": interfaces(),
        "smart": hq.smart_status(),
    }


def _device_name(item: dict) -> str:
    for k in ("name", "model", "adapter", "slot", "board_model", "manufacturer", "DeviceLocator"):
        v = item.get(k)
        if v:
            return str(v)
    return "UNKNOWN"


class HardwareStore:
    def __init__(self, db):
        self.db = db

    def save_snapshot(self, snap: dict) -> int:
        ts = datetime.now().isoformat(timespec="seconds")
        n = 0
        groups = (("cpu", [snap["cpu"]]), ("gpu", snap["gpu"]["gpus"]), ("memory_module", snap["memory_modules"]),
                  ("disk_drive", snap["disk_drives"]), ("volume", snap["volumes"]), ("board", [snap["board"]]),
                  ("monitor", snap["monitors"]), ("audio", snap["audio"] or []), ("printer", snap["printers"]),
                  ("network", snap["network"]), ("smart", snap.get("smart") or []))
        for kind, items in groups:
            for it in items:
                self.db.execute("INSERT INTO hardware_devices(ts,kind,name,details) VALUES(?,?,?,?)",
                                (ts, kind, _device_name(it), json.dumps(it, ensure_ascii=False, default=str)))
                n += 1
        self.db.log_activity("hardware_snapshot", f"devices: {n}", "hardware_center")
        return n

    def history(self, kind: str | None = None, limit: int = 300) -> list[dict]:
        if kind:
            rows = self.db.query("SELECT ts,kind,name,details FROM hardware_devices WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, limit))
        else:
            rows = self.db.query("SELECT ts,kind,name,details FROM hardware_devices ORDER BY id DESC LIMIT ?", (limit,))
        return [{"ts": r["ts"], "kind": r["kind"], "name": r["name"],
                 "details": json.loads(r["details"]) if r["details"] else {}} for r in rows]
