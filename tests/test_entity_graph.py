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


# ================= Task 1 (deepening): runtime-узлы — tools/processes/events =================
import json
import os


def _add_project(ctx, pid, name, path, techs):
    ctx.db.execute("INSERT OR REPLACE INTO projects(id, name, path, type, state) VALUES(?,?,?,?,?)",
                   (pid, name, path, "general", "manual"))
    ctx.db.execute("INSERT OR REPLACE INTO project_metadata(project_id, key, value) VALUES(?,?,?)",
                   (pid, "techs", json.dumps(techs)))


def _add_app(ctx, name, path):
    cur = ctx.db.execute("INSERT INTO applications(name, path, source, discovered_at) VALUES(?,?,?,?)",
                         (name, path, "test", "2026-12-20T00:00:00"))
    return cur.lastrowid


def _tools(*ids):
    return [{"id": t, "title": t.title(), "found": True, "version": "1.0", "path": "", "status": "OK"} for t in ids]


def test_runtime_tools_and_project_requires(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    _add_project(mini_ctx, 1, "Proj", str(mini_ctx.data_dir), ["Python"])
    ki = store.add_item("project", "Proj", ref="project:1")
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=_tools("python", "pip"), procs=[])
    kinds = {n["kind"] for n in g["nodes"]}
    assert "tool" in kinds
    tool_ids = {n["id"] for n in g["nodes"] if n["kind"] == "tool"}
    assert {"tool:python", "tool:pip"} <= tool_ids
    req = [(e["from"], e["to"]) for e in g["edges"] if e["relation"] == "requires"]
    assert (ki, "tool:python") in req and (ki, "tool:pip") in req


def test_runtime_process_runs_app(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    app_id = _add_app(mini_ctx, "MyApp", r"C:\apps\myapp.exe")
    ki = store.add_item("app", "MyApp", ref=f"app:{app_id}")
    procs = [{"pid": 100, "name": "myapp.exe", "exe": r"C:\apps\myapp.exe", "rss": 5000}]
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=procs)
    proc_nodes = [n for n in g["nodes"] if n["kind"] == "process"]
    assert len(proc_nodes) == 1 and proc_nodes[0]["id"] == "proc:100"
    runs = [(e["from"], e["to"], e["relation"]) for e in g["edges"] if e["relation"] == "runs"]
    assert (ki, "proc:100", "runs") in runs


def test_runtime_process_in_project(mini_ctx, tmp_path):
    store = KnowledgeStore(mini_ctx.db)
    proj_dir = tmp_path / "myproj"
    proj_dir.mkdir()
    _add_project(mini_ctx, 2, "MyProj", str(proj_dir), ["Python"])
    ki = store.add_item("project", "MyProj", ref="project:2")
    exe = os.path.join(str(proj_dir), "build", "tool.exe")
    procs = [{"pid": 200, "name": "tool.exe", "exe": exe, "rss": 100}]
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=procs)
    ins = [(e["from"], e["to"], e["relation"]) for e in g["edges"] if e["relation"] == "in"]
    assert ("proc:200", ki, "in") in ins


def test_runtime_event_launch_app(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    app_id = _add_app(mini_ctx, "MyApp", r"C:\apps\myapp.exe")
    ki = store.add_item("app", "MyApp", ref=f"app:{app_id}")
    mini_ctx.db.execute("INSERT INTO activity_log(ts, action, result, source) VALUES(?,?,?,?)",
                        ("2026-12-20T10:00:00", "launch MyApp", "ok", "ui"))
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=[])
    event_nodes = [n for n in g["nodes"] if n["kind"] == "event"]
    launch_nodes = [n for n in event_nodes if n["title"].startswith("launch MyApp")]
    assert len(launch_nodes) == 1                       # startup-event тоже в activity_log — ищем именно launch
    launch = [(e["from"], e["to"], e["relation"]) for e in g["edges"] if e["relation"] == "launch"]
    assert (launch_nodes[0]["id"], ki, "launch") in launch


def test_runtime_empty_sources_no_crash(mini_ctx):
    # monitor отсутствует, procs/tools пусты → нет tool/process-узлов, не падает.
    # event-узлы допустимы: activity_log содержит реальный "startup" (AppContext логирует при инициализации).
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=[])
    kinds = {n["kind"] for n in g["nodes"]}
    assert "tool" not in kinds and "process" not in kinds


def test_runtime_proc_cap_top40_by_rss(mini_ctx):
    procs = [{"pid": i, "name": f"p{i}", "exe": "", "rss": i} for i in range(50)]   # rss 0..49
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=procs)
    proc_nodes = [n for n in g["nodes"] if n["kind"] == "process"]
    assert len(proc_nodes) == 40                       # топ-40 по rss (pid 10..49)
    ids = {n["id"] for n in proc_nodes}
    assert "proc:49" in ids and "proc:0" not in ids


def test_runtime_stats_by_kind_and_relations(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    app_id = _add_app(mini_ctx, "MyApp", r"C:\apps\myapp.exe")
    store.add_item("app", "MyApp", ref=f"app:{app_id}")   # knowledge_item для runs-ребра
    procs = [{"pid": 1, "name": "myapp.exe", "exe": r"C:\apps\myapp.exe", "rss": 10}]
    g = eg.build_graph(mini_ctx, include_runtime=True, tools=[], procs=procs)
    st = g["stats"]
    assert "by_kind" in st and "relations" in st
    assert st["by_kind"].get("process") == 1
    assert st["relations"].get("runs") == 1


def test_include_runtime_false_no_runtime_nodes(mini_ctx):
    store = KnowledgeStore(mini_ctx.db)
    _add_app(mini_ctx, "MyApp", r"C:\apps\myapp.exe")
    procs = [{"pid": 1, "name": "x", "exe": "", "rss": 10}]
    g = eg.build_graph(mini_ctx, include_runtime=False, tools=_tools("python"), procs=procs)
    assert all(n["kind"] not in ("tool", "process", "event") for n in g["nodes"])
