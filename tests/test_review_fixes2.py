"""Review-fix pass for NEXUS MEMORY (final review findings 1-7)."""
import threading

from nexus.core.application import AppContext
from nexus.modules.nexus_memory.indexer import FileIndexer
from nexus.modules.nexus_memory.store import KnowledgeStore
from nexus.modules.nexus_memory.sync import sync_references

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path / "ctxdata")


def test_sync_with_real_stores(mini_ctx):
    """Finding 1 (Critical): real stores return sqlite3.Row, not dict — sync must not crash."""
    store = KnowledgeStore(mini_ctx.db)
    mini_ctx.db.execute("INSERT INTO applications(name, path, discovered_at) VALUES(?, ?, datetime('now'))", ("Notepad++", r"C:\apps\npp.exe"))
    mini_ctx.db.execute("INSERT INTO projects(name, path) VALUES(?, ?)", ("Dashboard", r"G:\Proj"))
    mini_ctx.db.execute("INSERT INTO ai_models(name, path) VALUES(?, ?)", ("llama3", r"C:\m\llama3.gguf"))
    r = sync_references(store, mini_ctx.apps, mini_ctx.projects, mini_ctx.ai)
    assert r == {"apps": 1, "projects": 1, "models": 1}
    assert store.find_by_ref("app:1")["title"] == "Notepad++"


def test_sync_persists_path_change(mini_ctx):
    """Finding 2 (Important): path change with same title must be persisted and converge."""
    store = KnowledgeStore(mini_ctx.db)
    apps1 = [{"id": 1, "name": "Npp", "path": r"C:\old\npp.exe"}]
    apps2 = [{"id": 1, "name": "Npp", "path": r"C:\new\npp.exe"}]

    class FakeStore:
        def list(self, search=""): return list(apps1)
    sync_references(store, FakeStore(), {"list": lambda search="": []}, {"models": lambda: []})
    class FakeStore2:
        def list(self, search=""): return list(apps2)
    r = sync_references(store, FakeStore2(), {"list": lambda search="": []}, {"models": lambda: []})
    it = store.find_by_ref("app:1")
    assert it["path"] == r"C:\new\npp.exe"
    r3 = sync_references(store, FakeStore2(), {"list": lambda search="": []}, {"models": lambda: []})
    assert r3["apps"] == 0                       # сошлось: больше не «изменилось»


def test_rescan_guard_while_in_flight(mini_ctx, qtbot):
    """Finding 3 (Important): no second concurrent scan."""
    from nexus.ui.pages.nexus_memory_page import NexusMemoryPage
    page = NexusMemoryPage(mini_ctx)
    qtbot.addWidget(page)
    calls = []
    orig = page.ctx.workers.stream
    def recorder(*a, **k):
        calls.append(1)
        return orig(*a, **k)
    page.ctx.workers.stream = recorder
    lid = page.fileindex.add_location(str(mini_ctx.data_dir))
    page.refresh_locations()
    page.loc_t.selectRow(0)
    page.rescan()
    assert calls == [1]
    inflight = threading.Event()                  # имитация незавершённого скана
    page._scan_cancel = inflight
    page.rescan()
    assert calls == [1]                           # второй запуск не стартовал
    assert "уже" in page.index_status.text()
    inflight.set()
    page.rescan()
    assert calls == [1, 1]


def test_overlapping_locations_keep_their_files(mini_ctx, tmp_path):
    """Finding 4 (Important): parent/sub locations do not steal each other's rows."""
    idx = FileIndexer(mini_ctx.db)
    parent = tmp_path / "tree"
    (parent / "sub").mkdir(parents=True)
    (parent / "top.txt").write_text("x")
    (parent / "sub" / "inner.txt").write_text("x")
    pid = idx.add_location(str(parent))
    sid = idx.add_location(str(parent / "sub"))
    idx.scan(pid)
    idx.scan(sid)
    assert len(idx.search_files("top.txt")) == 1
    assert len(idx.search_files("inner.txt")) == 2   # по записи на каталог (владение, не кража)
    idx.remove_location(sid)                      # удаление подкаталога не трогает родителя
    assert len(idx.search_files("inner.txt")) == 1   # строка осталась под родителем
    assert len(idx.search_files("top.txt")) == 1


def test_rescan_prunes_stale_rows(mini_ctx, tmp_path):
    """Finding 5 (Important): deleted files leave the index; no empty-index window."""
    idx = FileIndexer(mini_ctx.db)
    d = tmp_path / "docs"
    d.mkdir()
    (d / "keep.txt").write_text("x")
    gone = d / "gone.txt"
    gone.write_text("x")
    lid = idx.add_location(str(d))
    idx.scan(lid)
    gone.unlink()
    res = idx.scan(lid)
    assert res["files"] == 1
    assert idx.search_files("gone") == []


def test_cancelled_scan_keeps_indexed_at(mini_ctx, tmp_path):
    """Finding 8 (Minor, promoted behaviour): cancel does not fake a fresh index time."""
    idx = FileIndexer(mini_ctx.db)
    d = tmp_path / "docs"
    d.mkdir(); (d / "a.txt").write_text("x")
    lid = idx.add_location(str(d))
    cancel = threading.Event(); cancel.set()
    idx.scan(lid, cancel=cancel)
    loc = idx.locations()[0]
    assert loc["indexed_at"] is None              # скан не завершён — время не подделывается


def test_page_cancels_scan_on_hide(mini_ctx, qtbot):
    """Finding 6 (Important): leaving the page cancels the running scan."""
    from PySide6.QtGui import QHideEvent
    from nexus.ui.pages.nexus_memory_page import NexusMemoryPage
    page = NexusMemoryPage(mini_ctx)
    qtbot.addWidget(page)
    ev = threading.Event()
    page._scan_cancel = ev
    page.hideEvent(QHideEvent())
    assert ev.is_set()


def test_workerpool_cancels_do_not_leak(mini_ctx, qtbot):
    """Finding 7 (Important): completed streams remove their cancel events."""
    done = []
    def gen(cancel):
        yield [1]
    mini_ctx.workers.stream(gen, on_batch=lambda b: done.append(b), on_done=lambda r: None)
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    qtbot.waitUntil(lambda: len(mini_ctx.workers._cancels) == 0, timeout=5000)


def test_migration_6_rebuilds_knowledge_files(mini_ctx):
    assert mini_ctx.db.version() >= 6      # schema 6 = knowledge_files rebuild; 7 = extended plugins
    # фактическое свойство миграции 6 (владение файлом на каталог) проверяется
    # в test_overlapping_locations_keep_their_files
