"""Insights tabs (plan Task 4): Boot Analyzer, Network Intelligence, Resource Planner."""
import struct

from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


def _kv(key, type_id, value_bytes):
    b = key.encode("utf-8")
    return struct.pack("<Q", len(b)) + b + struct.pack("<I", type_id) + value_bytes


def _gguf_file(tmp_path):
    kvs = [_kv("general.architecture", 8, struct.pack("<Q", 5) + b"llama"),
           _kv("llama.block_count", 4, struct.pack("<I", 32)),
           _kv("llama.embedding_length", 4, struct.pack("<I", 4096)),
           _kv("llama.attention.head_count", 4, struct.pack("<I", 32)),
           _kv("llama.attention.head_count_kv", 4, struct.pack("<I", 8)),
           _kv("llama.key_length", 4, struct.pack("<I", 128))]
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs))
    for kv in kvs:
        data += kv
    p = tmp_path / "model.gguf"
    p.write_bytes(data)
    return str(p), 4_000_000_000


def test_boot_tab_exists_and_analyzes(window, mini_ctx, qtbot, monkeypatch):
    from nexus.adapters import boot_analyzer as ba
    monkeypatch.setattr(ba, "analyze_startup", lambda entries=None: [
        {"name": "App", "path": r"C:\Users\x\Downloads\app.exe", "source": "HKCU Run", "enabled": True,
         "publisher": None, "exe_exists": False, "location_class": "suspicious", "confidence": "low"}])
    monkeypatch.setattr(ba, "boot_performance", lambda runner=None:
                        {"available": True, "boot_time_ms": 15000, "slow_startups": [{"app": "Code", "degradation_ms": 800}], "reason": ""})
    page = window.pages["windows_control"]
    assert "Boot Analyzer" in [page.tabs.tabText(i) for i in range(page.tabs.count())]
    page.refresh_boot()
    qtbot.waitUntil(lambda: page.boot_t.rowCount() == 1, timeout=5000)
    assert page.boot_t.item(0, 0).text() == "App"
    page.check_boot_performance()
    qtbot.waitUntil(lambda: "15000" in page.boot_perf_l.text(), timeout=5000)


def test_network_tab_exists_and_lists(window, mini_ctx, qtbot, monkeypatch):
    from nexus.adapters import network_intel as ni
    from collections import namedtuple
    Addr = namedtuple("Addr", ["ip", "port"])
    Conn = namedtuple("Conn", ["fd", "family", "type", "laddr", "raddr", "status", "pid"])
    conns = [Conn(-1, 2, 1, Addr("127.0.0.1", 5000), Addr("1.2.3.4", 80), "ESTABLISHED", 123)]
    IO = namedtuple("IO", "bytes_sent bytes_recv packets_sent packets_recv drop_in err_in err_out in_errors out_errors")
    monkeypatch.setattr(ni, "active_connections", lambda limit=200, conn_fn=None, proc_name_fn=None:
                        [{"proto": "tcp", "laddr": "127.0.0.1:5000", "raddr": "1.2.3.4:80", "status": "ESTABLISHED", "pid": 123, "process": "chrome"}])
    monkeypatch.setattr(ni, "listening_ports", lambda conn_fn=None, proc_name_fn=None: [])
    monkeypatch.setattr(ni, "adapter_traffic", lambda io_fn=None: [{"adapter": "Ethernet", "bytes_sent": 100, "bytes_recv": 200, "packets": 3}])
    page = window.pages["system_monitor"]
    assert "Сеть" in [page.tabs.tabText(i) for i in range(page.tabs.count())]
    page.refresh_netintel()
    qtbot.waitUntil(lambda: page.net_conn_t.rowCount() == 1, timeout=5000)
    assert page.net_conn_t.item(0, 5).text() == "chrome"


def test_resource_planner_tab(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    from nexus.adapters import gpu as gpu_adapter
    monkeypatch.setattr(gpu_adapter, "read_gpus", lambda: {"available": False, "reason": "нет GPU", "gpus": []})
    path, size = _gguf_file(tmp_path)
    mini_ctx.db.execute("INSERT INTO ai_models(name,format,path,size_bytes,file_count,quantization,engine) VALUES(?,?,?,?,?,?,?)",
                        ("test-model", "GGUF", path, size, 1, "Q4", "llama.cpp"))
    page = window.pages["ai_center"]
    assert "Resource Planner" in [page.tabs.tabText(i) for i in range(page.tabs.count())]
    page.refresh_planner_models()
    assert page.planner_model.count() == 1
    page.planner_model.setCurrentIndex(0)
    page.run_planner()
    qtbot.waitUntil(lambda: "ОЦЕНКА" in page.planner_out.toPlainText(), timeout=5000)
    assert "test-model" in page.planner_out.toPlainText()


def test_router_commands(mini_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(mini_ctx, None)
    assert r.route("проанализируй загрузку")["action"] == ("page", "windows_control")
    assert r.route("сетевые соединения")["action"] == ("page", "system_monitor")
    assert r.route("ресурсы модели")["action"] == ("page", "ai_center")


def test_pages_still_build(window, mini_ctx, qtbot):
    for pid in ("windows_control", "system_monitor", "ai_center"):
        window.show_page(pid)
        assert window.stack.currentWidget() is window.pages[pid]


def test_boot_recommendations_before_analysis(window, mini_ctx, qtbot):
    """Finding 1: «Рекомендации» до анализа — не «не найдено», а просьба проанализировать."""
    page = window.pages["windows_control"]
    page.show_boot_recommendations()
    text = page.boot_rec_l.text()
    assert "не найдено" not in text
    assert "проанализ" in text.lower() or "сначала" in text.lower()


def test_run_planner_is_async(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    """Finding 2: run_planner не блокирует GUI — задача уходит в пул (busy сразу)."""
    from nexus.adapters import gpu as gpu_adapter
    monkeypatch.setattr(gpu_adapter, "read_gpus", lambda: {"available": False, "reason": "нет GPU", "gpus": []})
    path, size = _gguf_file(tmp_path)
    mini_ctx.db.execute("INSERT INTO ai_models(name,format,path,size_bytes,file_count,quantization,engine) VALUES(?,?,?,?,?,?,?)",
                        ("async-model", "GGUF", path, size, 1, "Q4", "llama.cpp"))
    page = window.pages["ai_center"]
    page.refresh_planner_models()
    page.planner_model.setCurrentIndex(0)
    page.run_planner()
    assert page._section_busy("planner")           # задача в пуле, GUI не ждал
    qtbot.waitUntil(lambda: "ОЦЕНКА" in page.planner_out.toPlainText(), timeout=5000)
