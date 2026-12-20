"""Privacy/safety guarantees: no outbound networking code, destructive actions gated."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "nexus"
FORBIDDEN = {"requests", "urllib.request", "http.client", "socket", "ftplib", "smtplib", "aiohttp", "httpx", "websockets", "xmlrpc"}


def imports(path):
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            yield from (a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            yield n.module


def test_no_network_client_imports():
    bad = [(str(p.relative_to(SRC)), m) for p in SRC.rglob("*.py") for m in imports(p) if m in FORBIDDEN or m.split(".")[0] in {"requests", "httpx", "aiohttp"}]
    # socket is allowed only for pure address conversion in system.py (no connections)
    bad = [b for b in bad if not (b[1] == "socket" and b[0].endswith("system.py"))]
    assert bad == []


def test_no_socket_connections_in_source():
    for p in SRC.rglob("*.py"):
        t = p.read_text(encoding="utf-8")
        assert ".connect((" not in t and "urlopen(" not in t, p


def test_terminate_and_file_ops_need_confirmation(tmp_path):
    import pytest
    from nexus.modules.file_commander import service as fc
    f = tmp_path / "a.txt"; f.write_text("x")
    with pytest.raises(fc.FileOpError):
        fc.execute(fc.plan("delete", [str(f)]))
    assert f.exists()


def test_activity_log_has_no_file_contents(tmp_path):
    from nexus.core.database import Database
    db = Database(tmp_path / "n.db"); db.log_activity("launch X", "ok", "t")
    cols = [r["name"] for r in db.query("PRAGMA table_info(activity_log)")]
    assert cols == ["id", "ts", "action", "result", "source"]
