"""Network Intelligence adapter (plan Task 2): connections, ports, traffic — read-only."""
from collections import namedtuple

from nexus.adapters import network_intel as ni

import pytest

Addr = namedtuple("Addr", ["ip", "port"])
Conn = namedtuple("Conn", ["fd", "family", "type", "laddr", "raddr", "status", "pid"])


def _conn(laddr, raddr, status="ESTABLISHED", pid=123):
    return Conn(-1, 2, 1, Addr(*laddr), Addr(*raddr) if raddr else None, status, pid)


def test_active_connections_with_process_names():
    conns = [_conn(("127.0.0.1", 5000), ("1.2.3.4", 80)), _conn(("0.0.0.0", 22), None, "LISTEN", 7)]
    res = ni.active_connections(conn_fn=lambda kind="inet": conns,
                                proc_name_fn=lambda pid: "chrome" if pid == 123 else None)
    assert len(res) == 2
    est = [c for c in res if c["status"] == "ESTABLISHED"][0]
    assert est["process"] == "chrome" and est["laddr"] == "127.0.0.1:5000" and est["raddr"] == "1.2.3.4:80"


def test_active_connections_process_without_name_is_none():
    conns = [_conn(("10.0.0.1", 80), ("1.1.1.1", 443), pid=99)]
    res = ni.active_connections(conn_fn=lambda kind="inet": conns, proc_name_fn=lambda pid: None)
    assert res[0]["process"] is None


def test_active_connections_respects_limit():
    conns = [_conn(("10.0.0.%d" % i, 80), None, "LISTEN", i) for i in range(10)]
    res = ni.active_connections(limit=3, conn_fn=lambda kind="inet": conns, proc_name_fn=lambda pid: "p")
    assert len(res) == 3


def test_active_connections_proc_error_skips_gracefully():
    conns = [_conn(("10.0.0.1", 80), None, "LISTEN", 5)]
    def boom(pid):
        raise OSError("access denied")
    res = ni.active_connections(conn_fn=lambda kind="inet": conns, proc_name_fn=boom)
    assert res[0]["process"] is None  # honest skip, not a crash


def test_listening_ports_filters_listen():
    conns = [_conn(("0.0.0.0", 22), None, "LISTEN", 7), _conn(("127.0.0.1", 5000), ("1.2.3.4", 80), "ESTABLISHED", 9)]
    ports = ni.listening_ports(conn_fn=lambda kind="inet": conns, proc_name_fn=lambda pid: "sshd" if pid == 7 else None)
    assert len(ports) == 1 and ports[0]["laddr"] == "0.0.0.0:22" and ports[0]["process"] == "sshd"


def test_adapter_traffic():
    io = {"Ethernet": namedtuple("IO", "bytes_sent bytes_recv packets_sent packets_recv drop_in err_in err_out in_errors out_errors")
          (1000, 2000, 10, 20, 0, 0, 0, 0, 0),
          "Wi-Fi": namedtuple("IO", "bytes_sent bytes_recv packets_sent packets_recv drop_in err_in err_out in_errors out_errors")(5, 6, 1, 1, 0, 0, 0, 0, 0)}
    res = ni.adapter_traffic(io_fn=lambda pernic=True: io)
    by = {r["adapter"]: r for r in res}
    assert by["Ethernet"]["bytes_sent"] == 1000 and by["Wi-Fi"]["bytes_recv"] == 6


def test_summary():
    conns = [_conn(("0.0.0.0", 22), None, "LISTEN", 7), _conn(("127.0.0.1", 1), ("2.2.2.2", 2), "ESTABLISHED", 8)]
    io = {"Ethernet": namedtuple("IO", "bytes_sent bytes_recv packets_sent packets_recv drop_in err_in err_out in_errors out_errors")(100, 200, 1, 2, 0, 0, 0, 0, 0)}
    res = ni.summary(conn_fn=lambda kind="inet": conns, proc_name_fn=lambda pid: "x", io_fn=lambda pernic=True: io)
    assert res["connections"] == 2 and res["listening"] == 1 and res["adapters"] == 1
    assert res["totals"]["bytes_sent"] == 100


def test_collect_single_walk():
    """collect() — один проход net_connections + один net_io_counters; счётчики согласованы."""
    calls = {"net": 0, "io": 0}
    conns = [_conn(("0.0.0.0", 22), None, "LISTEN", 7), _conn(("127.0.0.1", 1), ("2.2.2.2", 2), "ESTABLISHED", 8)]
    def conn_fn(kind="inet"):
        calls["net"] += 1
        return conns
    io = {"Ethernet": namedtuple("IO", "bytes_sent bytes_recv packets_sent packets_recv drop_in err_in err_out in_errors out_errors")(100, 200, 1, 2, 0, 0, 0, 0, 0)}
    def io_fn(pernic=True):
        calls["io"] += 1
        return io
    res = ni.collect(conn_fn=conn_fn, proc_name_fn=lambda pid: "x", io_fn=io_fn)
    assert calls["net"] == 1 and calls["io"] == 1     # по одному проходу на источник
    assert len(res["connections"]) == 2 and len(res["listening"]) == 1
    assert res["summary"]["connections"] == 2 and res["summary"]["listening"] == 1 and res["summary"]["adapters"] == 1
    assert res["summary"]["totals"]["bytes_sent"] == 100
