"""Network Intelligence (spec 3.0 §6.12; plan increment 5 Task 2) — active connections,
listening ports, per-adapter traffic. READ-ONLY: no device scanning, no traffic capture,
no network modification. Per-process names are best-effort (AccessDenied → honest None)."""
import logging

import psutil

log = logging.getLogger("nexus.network_intel")


def _fmt(addr) -> str:
    if not addr:
        return ""
    try:
        return f"{addr.ip}:{addr.port}"
    except AttributeError:
        return str(addr)


def _default_proc_name(pid):
    if not pid:
        return None
    try:
        return psutil.Process(pid).name()
    except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
        return None                      # honest skip, never a crash


def active_connections(limit: int = 200, conn_fn=None, proc_name_fn=None) -> list:
    conn_fn = conn_fn or (lambda: psutil.net_connections(kind="inet"))
    proc_name_fn = proc_name_fn or _default_proc_name
    try:
        conns = conn_fn()
    except Exception as e:
        log.warning("net_connections unavailable: %s", e)
        return []
    out = []
    for c in conns[:limit]:
        try:
            pid = getattr(c, "pid", None)
        except Exception:
            pid = None
        try:
            process = proc_name_fn(pid)
        except Exception:
            process = None                  # honest skip of the name, connection still listed
        out.append({"proto": "tcp" if getattr(c, "type", None) == 1 else "udp/other",
                    "laddr": _fmt(getattr(c, "laddr", None)),
                    "raddr": _fmt(getattr(c, "raddr", None)),
                    "status": getattr(c, "status", "") or "",
                    "pid": pid,
                    "process": process})
    return out


def listening_ports(conn_fn=None, proc_name_fn=None) -> list:
    conns = active_connections(limit=1000, conn_fn=conn_fn, proc_name_fn=proc_name_fn)
    return [c for c in conns if (c["status"] or "").upper() == "LISTEN"]


def adapter_traffic(io_fn=None) -> list:
    io_fn = io_fn or (lambda: psutil.net_io_counters(pernic=True))
    try:
        counters = io_fn()
    except Exception as e:
        log.warning("net_io_counters unavailable: %s", e)
        return []
    out = []
    for name, c in counters.items():
        out.append({"adapter": name,
                    "bytes_sent": getattr(c, "bytes_sent", 0),
                    "bytes_recv": getattr(c, "bytes_recv", 0),
                    "packets": (getattr(c, "packets_sent", 0) or 0) + (getattr(c, "packets_recv", 0) or 0)})
    return out


def summary(conn_fn=None, proc_name_fn=None, io_fn=None) -> dict:
    conns = active_connections(limit=1000, conn_fn=conn_fn, proc_name_fn=proc_name_fn)
    listening = [c for c in conns if (c["status"] or "").upper() == "LISTEN"]
    traffic = adapter_traffic(io_fn=io_fn)
    totals = {"bytes_sent": sum(t["bytes_sent"] for t in traffic),
              "bytes_recv": sum(t["bytes_recv"] for t in traffic)}
    return {"connections": len(conns), "listening": len(listening),
            "adapters": len(traffic), "totals": totals}


def collect(conn_fn=None, proc_name_fn=None, io_fn=None) -> dict:
    """Однопроходный снимок (deferred-minor fix): один проход net_connections + один net_io_counters.
    Возвращает connections/listening/traffic/summary — счётчики summary из того же прохода, что и
    таблица (честный N), без расхождения «summary 1000 vs table 200»."""
    conns = active_connections(limit=1000, conn_fn=conn_fn, proc_name_fn=proc_name_fn)
    listening = [c for c in conns if (c["status"] or "").upper() == "LISTEN"]
    traffic = adapter_traffic(io_fn=io_fn)
    totals = {"bytes_sent": sum(t["bytes_sent"] for t in traffic),
              "bytes_recv": sum(t["bytes_recv"] for t in traffic)}
    return {"connections": conns, "listening": listening, "traffic": traffic,
            "summary": {"connections": len(conns), "listening": len(listening),
                        "adapters": len(traffic), "totals": totals}}
