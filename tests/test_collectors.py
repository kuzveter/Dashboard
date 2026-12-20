import time
from nexus.adapters import gpu, system
from nexus.modules.system_monitor.processes import ProcessProtected, ProcessTable, is_protected, terminate
from nexus.modules.system_monitor.store import MetricsStore
from nexus.core.database import Database


def test_gpu_parse_and_absent():
    txt = "NVIDIA RTX 4070, 35, 2048, 12282, 55, 60.5, 1500, 9000, 551.23\n"
    g = gpu.parse_gpu_csv(txt)[0]
    assert g["name"] == "NVIDIA RTX 4070" and g["util"] == 35 and g["mem_total_mb"] == 12282 and g["driver"] == "551.23"
    assert gpu.parse_gpu_csv("X, [N/A], 1, 2, [N/A], [N/A], 1, 1, 5\n")[0]["util"] is None
    assert gpu.parse_compute_apps("123, 456\nbad\n") == {123: 456.0}


def test_gpu_absent_message(monkeypatch):
    monkeypatch.setattr(gpu.shutil, "which", lambda x: None)
    r = gpu.read_gpus()
    assert r["available"] is False and r["gpus"] == [] and r["reason"]


def test_system_readings_real():
    m = system.memory()
    assert m["total"] > 0 and 0 <= m["percent"] <= 100
    c = system.cpu_static()
    assert c["logical"] >= 1 and c["name"]
    assert any(d["total"] for d in system.disks())
    n = system.NetSampler(); n.sample(); time.sleep(0.1)
    assert n.sample()["down"] is not None


def test_gateway_dns_parsers():
    route = "Iface\tDestination\tGateway\n eth0\t00000000\t0101A8C0\t0003\n"
    assert system.parse_default_gateway(route) == "192.168.1.1"
    assert system.parse_resolv("nameserver 1.1.1.1\nnameserver 8.8.8.8\n") == ["1.1.1.1", "8.8.8.8"]


def test_process_table_and_protection():
    t = ProcessTable(); t.snapshot(); time.sleep(0.2)
    rows = t.snapshot()
    import os
    me = next(r for r in rows if r["pid"] == os.getpid())
    assert me["rss"] > 0 and me["protected"]
    with pytest.raises(ProcessProtected):
        terminate(os.getpid())
    assert is_protected(1, "init") and is_protected(4, "x") and is_protected(500, "LSASS.exe")


def test_terminate_child(tmp_path):
    import subprocess, sys
    p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"])
    assert terminate(p.pid) in ("terminated", "killed")
    assert p.wait(5) is not None


def test_metrics_store_retention(tmp_path):
    db = Database(tmp_path / "n.db"); s = MetricsStore(db)
    now = time.time()
    s.add(now - 40 * 86400, {"cpu": 1.0}); s.add(now - 10, {"cpu": 5.0, "ram": None})
    assert s.prune(max_days=30) == 1 and s.count() == 1
    assert s.history("cpu", 60)[0][1] == 5.0
    for i in range(20): s.add(now - 5 + i * 0.01, {"cpu": float(i)})
    assert s.prune(max_rows=5) > 0 and s.count() == 5


import pytest  # noqa: E402
