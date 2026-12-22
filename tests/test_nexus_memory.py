"""NEXUS MEMORY: DB migration 5 + KnowledgeStore (plan Task 1)."""
from nexus.core.application import AppContext
from nexus.modules.nexus_memory.store import KnowledgeStore

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


def test_migration_5_creates_knowledge_tables(mini_ctx):
    assert mini_ctx.db.version() >= 5      # schema 5 = NEXUS MEMORY; schema 6 = knowledge_files rebuild
    for table in ("knowledge_items", "knowledge_tags", "knowledge_item_tags",
                  "knowledge_links", "knowledge_changes", "indexed_locations", "knowledge_files"):
        rows = mini_ctx.db.query(f"SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
        assert rows, f"missing table {table}"


def test_app_context_has_memory_and_fileindex(mini_ctx):
    """ctx.memory / ctx.fileindex доступны из AppContext (лёгкие конструкторы, без циклов)."""
    from nexus.modules.nexus_memory.indexer import FileIndexer
    assert isinstance(mini_ctx.memory, KnowledgeStore)
    assert isinstance(mini_ctx.fileindex, FileIndexer)
    assert mini_ctx.memory.add_item("note", "via ctx") > 0


def test_item_crud_and_change_history(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    iid = store.add_item("note", "Идея: хоткей для палитры", detail="Ctrl+K уже занят поиском")
    assert iid > 0
    store.update_item(iid, note="дополнение: проверить конфликт")
    it = store.item(iid)
    assert it["note"] == "дополнение: проверить конфликт"
    assert len(it["changes"]) == 1 and "дополнение" in it["changes"][0]["what"]
    store.update_item(iid, title="Идея: хоткей v2")
    assert len(store.history(iid)) == 2
    store.delete_item(iid)
    assert store.item(iid) is None


def test_tags_dedup_and_counters(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A")
    b = store.add_item("note", "B")
    store.set_tags(a, ["python", "ui"])
    store.set_tags(a, ["python", "ide"])        # повтор — без дублей
    store.set_tags(b, ["python"])
    tags = {t["name"]: t["n"] for t in store.tags()}
    assert tags["python"] == 2 and tags["ide"] == 1
    assert sorted(store.item(a)["tags"]) == ["ide", "python"]
    rows = store.items(tag="python")
    assert {r["title"] for r in rows} == {"A", "B"}


def test_links_no_self_link(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A")
    b = store.add_item("project", "B")
    store.link(a, b)
    assert store.item(a)["links"][0]["to_id"] == b
    store.unlink(store.item(a)["links"][0]["id"])
    assert store.item(a)["links"] == []
    with pytest.raises(ValueError):
        store.link(a, a)


def test_items_filters(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    store.add_item("note", "Python venv кеш")
    store.add_item("error", "MSVC не найден", detail="link.exe отсутствует")
    assert len(store.items(kind="note")) == 1
    assert len(store.items(search="msvc")) == 1
    assert len(store.items(search="venv")) == 1


def test_export_and_clear(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A", detail="d")
    store.set_tags(a, ["t1"])
    b = store.add_item("note", "B")
    store.link(a, b)
    data = store.export_json()
    assert data["items"] and data["items"][0]["tags"] == ["t1"]
    assert store.clear() >= 2
    assert store.items() == []


def test_find_by_ref(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    store.add_item("app", "Notepad++", ref="app:1", source="auto")
    assert store.find_by_ref("app:1")["title"] == "Notepad++"
    assert store.find_by_ref("app:999") is None
