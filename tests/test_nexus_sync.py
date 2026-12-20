"""NEXUS MEMORY: auto-sync of catalogs + global search & Command Router integration (plan Task 3)."""
from types import SimpleNamespace

from nexus.core.application import AppContext
from nexus.core.control import CommandRouter
from nexus.core.search import global_search
from nexus.modules.nexus_memory.store import KnowledgeStore
from nexus.modules.nexus_memory.sync import sync_references

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


def test_sync_is_idempotent(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    apps = SimpleNamespace(list=lambda search="": [{"id": 1, "name": "Notepad++", "path": r"C:\apps\npp.exe"},
                                                  {"id": 2, "name": "VS Code", "path": r"C:\apps\code.exe"}])
    projects = SimpleNamespace(list=lambda search="": [{"id": 3, "name": "Dashboard", "path": r"G:\Project\Dashboard_2"}])
    models = SimpleNamespace(models=lambda: [{"name": "llama3-8b", "path": r"C:\models\llama3.gguf"}])
    r1 = sync_references(store, apps, projects, models)
    assert r1["apps"] == 2 and r1["projects"] == 1 and r1["models"] == 1
    r2 = sync_references(store, apps, projects, models)
    assert r2 == {"apps": 0, "projects": 0, "models": 0}      # ничего не изменилось и не задублировано
    assert len(store.items()) == 4
    it = store.find_by_ref("app:1")
    assert it["title"] == "Notepad++" and it["source"] == "auto"


def test_sync_updates_changed_title(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    apps = SimpleNamespace(list=lambda search="": [{"id": 1, "name": "Old Name", "path": ""}])
    sync_references(store, apps, SimpleNamespace(list=lambda search="": []), SimpleNamespace(models=lambda: []))
    apps2 = SimpleNamespace(list=lambda search="": [{"id": 1, "name": "New Name", "path": ""}])
    sync_references(store, apps2, SimpleNamespace(list=lambda search="": []), SimpleNamespace(models=lambda: []))
    assert store.find_by_ref("app:1")["title"] == "New Name"
    assert len(store.items()) == 1


def test_global_search_finds_knowledge(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    store.add_item("note", "Как сбросить кеш nvidia", detail="nvidia-smi")
    idx_files = mini_ctx.db
    idx_files.execute("INSERT INTO indexed_locations(path,added_at) VALUES(?,datetime('now'))", (r"C:\docs",))
    loc = idx_files.query("SELECT id FROM indexed_locations")[0]["id"]
    idx_files.execute("INSERT INTO knowledge_files(location_id,path,name,ext,size_bytes) VALUES(?,?,?,?,?)",
                      (loc, r"C:\docs\nvidia_setup.md", "nvidia_setup.md", ".md", 100))
    res = global_search(mini_ctx, "nvidia")
    kinds = {r["category"] for r in res}
    assert "Знание" in kinds and "Файл (индекс)" in kinds


def test_router_knowledge_query(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    store.add_item("note", "Как сбросить кеш nvidia")
    r = CommandRouter(mini_ctx, None).route("что ты знаешь про nvidia")
    assert r["status"] == "DONE" and r["action"] == ("page", "nexus_memory")
    assert "nvidia" in r["text"].lower()


def test_router_knowledge_empty_is_honest(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("что ты знаешь про квантовые компьютеры")
    assert r["status"] == "DONE" and "не нашёл" in r["text"]


def test_router_opens_memory_page(mini_ctx):
    assert CommandRouter(mini_ctx, None).route("открой базу знаний")["action"] == ("page", "nexus_memory")
