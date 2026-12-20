import logging
import os
import subprocess
import time
from datetime import datetime

import psutil

log = logging.getLogger("nexus.processes")

PROTECTED_NAMES = {"system", "system idle process", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
                   "services.exe", "lsass.exe", "svchost.exe", "dwm.exe", "fontdrvhost.exe", "explorer.exe",
                   "memcompression", "secure system", "init", "systemd", "kthreadd"}


class ProcessProtected(Exception):
    pass


def is_protected(pid: int, name: str) -> bool:
    return pid <= 4 or pid == os.getpid() or (name or "").lower() in PROTECTED_NAMES


class ProcessTable:
    """Keeps Process objects between calls so cpu_percent has a baseline."""

    def __init__(self):
        self._procs: dict[int, psutil.Process] = {}
        self._io: dict[int, tuple[float, int]] = {}

    def snapshot(self, exclude: set[str] | None = None) -> list[dict]:
        exclude = {e.lower() for e in (exclude or set())}
        alive, rows = set(), []
        ncpu = psutil.cpu_count() or 1
        for p in psutil.process_iter():
            pid = p.pid
            alive.add(pid)
            proc = self._procs.setdefault(pid, p)
            try:
                with proc.oneshot():
                    name = proc.name()
                    if name.lower() in exclude:
                        continue
                    row = {"pid": pid, "name": name, "cpu": proc.cpu_percent(None) / ncpu,
                           "rss": proc.memory_info().rss, "user": _safe(proc.username), "exe": _safe(proc.exe),
                           "started": datetime.fromtimestamp(proc.create_time()).strftime("%Y-%m-%d %H:%M:%S"),
                           "disk_bps": None}
                    try:
                        io = proc.io_counters()
                        total, now = io.read_bytes + io.write_bytes, time.monotonic()
                        prev = self._io.get(pid)
                        if prev and now > prev[0]:
                            row["disk_bps"] = max(0.0, (total - prev[1]) / (now - prev[0]))
                        self._io[pid] = (now, total)
                    except (psutil.Error, AttributeError):
                        pass
                    row["protected"] = is_protected(pid, name)
                    rows.append(row)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        for pid in set(self._procs) - alive:
            self._procs.pop(pid, None)
            self._io.pop(pid, None)
        return rows


def _safe(fn):
    try:
        return fn()
    except (psutil.Error, OSError):
        return None


def details(pid: int) -> dict:
    p = psutil.Process(pid)
    with p.oneshot():
        return {"pid": pid, "name": p.name(), "exe": _safe(p.exe), "cmdline": _safe(p.cmdline), "cwd": _safe(p.cwd),
                "status": p.status(), "threads": p.num_threads(), "parent": p.ppid(), "user": _safe(p.username)}


def terminate(pid: int, timeout: float = 3.0) -> str:
    """Terminate (then kill). Refuses protected processes. Caller must confirm with the user first."""
    p = psutil.Process(pid)
    if is_protected(pid, p.name()):
        raise ProcessProtected(f"{p.name()} (PID {pid}) защищён от завершения")
    p.terminate()
    try:
        p.wait(timeout)
        return "terminated"
    except psutil.TimeoutExpired:
        p.kill()
        return "killed"


def restart(pid: int) -> int:
    """Restart only a non-protected process with a known exe and command line. Returns new PID."""
    p = psutil.Process(pid)
    exe, cmd, cwd = _safe(p.exe), _safe(p.cmdline), _safe(p.cwd)
    if is_protected(pid, p.name()):
        raise ProcessProtected(f"{p.name()} защищён")
    if not exe or not cmd:
        raise ValueError("недостаточно данных (путь или командная строка) для безопасного перезапуска")
    terminate(pid)
    return subprocess.Popen(cmd, cwd=cwd).pid
