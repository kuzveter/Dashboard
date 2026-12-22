"""Entity graph service (plan Task 1): nodes/edges from knowledge links + shared tags."""
from nexus.core.application import AppContext
from nexus.modules.entity_graph import service as eg
from nexus.modules.nexus_memory.store import KnowledgeStore

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path / "ctxdata")


def test_build_graph_links_and_tags(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("project", "Proj A", ref="project:1")
    b = store.add_item("app", "App B", ref="app:2")
    c = store.add_item("note", "Note C")
    store.link(a, b)                                  # явная связь A-B
    store.set_tags(a, ["python"]); store.set_tags(b, ["python"]); store.set_tags(c, ["python"])
    g = eg.build_graph(mini_ctx)
    assert len(g["nodes"]) == 3
    by_id = {n["id"]: n for n in g["nodes"]}
    assert by_id[a]["kind"] == "project" and by_id[a]["ref"] == "project:1"
    edges = {(e["from"], e["to"]): e for e in g["edges"]}
    ab = edges[(min(a, b), max(a, b))]
    assert ab["relation"] == "link"                   # link приоритетнее tag (дедуп пары)
    ac = edges[(min(a, c), max(a, c))]
    assert ac["relation"] == "tag" and "python" in ac["detail"]
    assert g["stats"]["links"] == 1 and g["stats"]["tag_edges"] == 2


def test_build_graph_empty(mini_ctx):
    g = eg.build_graph(mini_ctx)
    assert g["nodes"] == [] and g["edges"] == [] and g["stats"]["nodes"] == 0


def test_tag_group_cap_skipped(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    ids = [store.add_item("note", f"N{i}") for i in range(5)]
    for i in ids:
        store.set_tags(i, ["bigtag"])
    g = eg.build_graph(mini_ctx, tag_group_cap=3)     # группа 5 > cap 3 → пропуск, без взрыва
    assert g["stats"]["skipped_tag_groups"] == 1
    assert g["edges"] == []


def test_link_and_tag_same_pair_dedup(mini_ctx):
    """Review Focus: link + tag между той же парой → одно ребро (relation=link)."""
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A"); b = store.add_item("note", "B")
    store.link(a, b, "uses")
    store.set_tags(a, ["x"]); store.set_tags(b, ["x"])
    g = eg.build_graph(mini_ctx)
    pairs = [(e["from"], e["to"]) for e in g["edges"]]
    assert len(pairs) == 1                            # одно ребро на пару
    assert g["edges"][0]["relation"] == "link" and g["edges"][0]["detail"] == "uses"


def test_related(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("project", "A"); b = store.add_item("app", "B"); iso = store.add_item("note", "Iso")
    store.link(a, b)
    rel = eg.related(mini_ctx, a)
    assert len(rel) == 1 and rel[0]["neighbor_id"] == b and rel[0]["relation"] == "link"
    rel_b = eg.related(mini_ctx, b)                   # симметрично (неориентированный граф)
    assert len(rel_b) == 1 and rel_b[0]["neighbor_id"] == a
    assert eg.related(mini_ctx, iso) == []            # изолированный узел
    assert eg.related(mini_ctx, 99999) == []          # несуществующий id


def test_stats(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A"); store.add_item("note", "B")
    s = eg.stats(mini_ctx)
    assert s["nodes"] == 2 and s["edges"] == 0 and s["links"] == 0 and s["tag_edges"] == 0
