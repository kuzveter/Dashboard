"""CPU / RAM / storage / network readings via psutil. Unknown values are None, never invented."""
import platform
import re
import shutil
import subprocess
import sys
import time

import psutil

from nexus.adapters.platform_utils import IS_WIN


def cpu_name() -> str:
    try:
        if IS_WIN:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "UNKNOWN"


def cpu_static() -> dict:
    return {"name": cpu_name(), "arch": platform.machine() or "UNKNOWN",
            "physical": psutil.cpu_count(logical=False), "logical": psutil.cpu_count(logical=True)}


def cpu_freq() -> dict | None:
    try:
        f = psutil.cpu_freq()
        return {"current": f.current, "max": f.max} if f else None
    except Exception:
        return None


def memory() -> dict:
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    return {"total": vm.total, "used": vm.total - vm.available, "free": vm.free, "available": vm.available,
            "percent": vm.percent, "swap_total": sw.total, "swap_used": sw.used, "swap_percent": sw.percent}


_SKIP_FS = {"squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2"}


def disks() -> list[dict]:
    out = []
    for p in psutil.disk_partitions(all=False):
        if p.fstype.lower() in _SKIP_FS or "cdrom" in p.opts:
            continue
        item = {"device": p.device, "mount": p.mountpoint, "fstype": p.fstype, "model": None, "readonly": "ro" in p.opts.split(",")}
        try:
            u = shutil.disk_usage(p.mountpoint)
            item.update(total=u.total, free=u.free, used=u.used, percent=round(u.used / u.total * 100, 1) if u.total else 0.0, status="OK")
        except OSError as e:
            item.update(total=None, free=None, used=None, percent=None, status=f"недоступен: {e.strerror or e}")
        out.append(item)
    return out


class NetSampler:
    """Computes up/down speed from counter deltas."""

    def __init__(self):
        self._last = None

    def sample(self) -> dict:
        c, t = psutil.net_io_counters(), time.monotonic()
        res = {"down": None, "up": None, "total_recv": c.bytes_recv, "total_sent": c.bytes_sent}
        if self._last:
            dt = t - self._last[0]
            if dt > 0:
                res["down"] = max(0.0, (c.bytes_recv - self._last[1]) / dt)
                res["up"] = max(0.0, (c.bytes_sent - self._last[2]) / dt)
        self._last = (t, c.bytes_recv, c.bytes_sent)
        return res


class DiskIoSampler:
    def __init__(self):
        self._last = None

    def sample(self) -> dict:
        try:
            c, t = psutil.disk_io_counters(), time.monotonic()
        except Exception:
            c = None
        if c is None:
            return {"read": None, "write": None}
        res = {"read": None, "write": None}
        if self._last:
            dt = t - self._last[0]
            if dt > 0:
                res = {"read": max(0.0, (c.read_bytes - self._last[1]) / dt), "write": max(0.0, (c.write_bytes - self._last[2]) / dt)}
        self._last = (t, c.read_bytes, c.write_bytes)
        return res


def interfaces() -> list[dict]:
    stats, addrs, out = psutil.net_if_stats(), psutil.net_if_addrs(), []
    for name, st in stats.items():
        ip = mask = None
        for a in addrs.get(name, []):
            if a.family.name == "AF_INET":
                ip, mask = a.address, a.netmask
        out.append({"name": name, "up": st.isup, "speed_mbps": st.speed or None, "ip": ip, "mask": mask})
    return out


def parse_default_gateway(route_text: str) -> str | None:
    """Parse /proc/net/route content."""
    import socket, struct
    for line in route_text.splitlines()[1:]:
        f = line.split()
        if len(f) > 2 and f[1] == "00000000":
            return socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))
    return None


def parse_resolv(text: str) -> list[str]:
    return re.findall(r"^nameserver\s+(\S+)", text, re.M)


def gateway_dns() -> dict:
    """Returns {'gateway','dns','source'}; None/[] when unknown."""
    try:
        if IS_WIN:
            ps = ("Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway} | Select-Object -First 1 | "
                  "ForEach-Object { $_.IPv4DefaultGateway.NextHop; ($_.DNSServer.ServerAddresses -join ',') }")
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=8,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
            if lines:
                return {"gateway": lines[0], "dns": lines[1].split(",") if len(lines) > 1 else [], "source": "Get-NetIPConfiguration"}
            return {"gateway": None, "dns": [], "source": "Get-NetIPConfiguration"}
        gw = parse_default_gateway(open("/proc/net/route").read())
        dns = parse_resolv(open("/etc/resolv.conf").read())
        return {"gateway": gw, "dns": dns, "source": "/proc/net/route, resolv.conf"}
    except Exception:
        return {"gateway": None, "dns": [], "source": "UNKNOWN"}


def active_interface() -> dict | None:
    cands = [i for i in interfaces() if i["up"] and i["ip"] and not i["ip"].startswith("127.")]
    return cands[0] if cands else None
