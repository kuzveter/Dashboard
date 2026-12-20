from nexus.modules.system_intelligence.engine import IntelligenceEngine, Thresholds


def feed(e, n, step=1.0, **kw):
    out = []
    for i in range(n):
        s = {"ts": 1000 + i * step, "cpu": 10, "ram": 40, "disks": [], "procs": None}
        s.update({k: (v(i) if callable(v) else v) for k, v in kw.items()})
        out += e.feed(s)
    return out


def test_single_spike_is_not_a_finding():
    e = IntelligenceEngine()
    assert not feed(e, 100, cpu=lambda i: 100 if i == 50 else 10)


def test_sustained_cpu():
    f = feed(IntelligenceEngine(), 90, cpu=95)
    assert any(x.key == "cpu_high" and x.evidence and x.confidence for x in f)


def test_ram_growth_vs_stable():
    assert not feed(IntelligenceEngine(), 400, ram=50)
    f = feed(IntelligenceEngine(), 400, ram=lambda i: 40 + i * 0.05)
    assert any(x.key == "ram_growth" and x.kind == "assumption" for x in f)


def test_disk_needs_confirmations():
    e = IntelligenceEngine()
    d = [{"mount": "C:", "percent": 97.0}]
    r1 = e.feed({"ts": 1, "cpu": 1, "ram": 1, "disks": d})
    r2 = e.feed({"ts": 2, "cpu": 1, "ram": 1, "disks": d})
    r3 = e.feed({"ts": 3, "cpu": 1, "ram": 1, "disks": d})
    assert not r1 and not r2 and r3[0].severity == "critical"


def test_disk_missing_and_unavailable():
    e = IntelligenceEngine()
    e.feed({"ts": 1, "cpu": 1, "ram": 1, "disks": [{"mount": "E:", "percent": 10.0}]})
    r = e.feed({"ts": 2, "cpu": 1, "ram": 1, "disks": []})
    assert r[0].key == "disk_missing:E:"
    r = e.feed({"ts": 3, "cpu": 1, "ram": 1, "disks": [{"mount": "F:", "percent": None, "status": "x"}]})
    assert any(x.key == "disk_unavailable:F:" for x in r)


def test_hot_process_and_app_errors():
    e = IntelligenceEngine()
    out = []
    for i in range(6):
        out += e.feed({"ts": 100 + i * 5, "cpu": 1, "ram": 1, "disks": None, "procs": [{"pid": 7, "name": "miner.exe", "cpu": 80}]})
    assert any(x.key == "proc_hot:miner.exe" for x in out)
    e2 = IntelligenceEngine()
    for t in (1, 2, 3): e2.record_app_error(t)
    assert e2.feed({"ts": 4, "cpu": 1, "ram": 1, "disks": None})[0].key == "app_errors"


def test_readonly_disk_ignored():
    e = IntelligenceEngine()
    d = [{"mount": "/img", "percent": 100.0, "readonly": True}]
    assert not any(e.feed({"ts": t, "cpu": 1, "ram": 1, "disks": d}) for t in range(5))
