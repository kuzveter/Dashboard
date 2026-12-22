"""Entity graph / data links (spec 3.0 §6; plan increment 9) — connections between knowledge
entities (apps, projects, AI models, notes, indexed files) via explicit links and shared tags.
READ-ONLY derivation from the existing knowledge base (knowledge_items/links/tags); no new
storage, no migrations. Edges are undirected (one per pair); a pair with both a link and a shared
tag collapses to a single "link" edge (review-focus dedup). Shared-tag pairwise edges are capped
per tag group to avoid O(n²) blow-up on huge tag groups."""
import logging

log = logging.getLogger("nexus.entity_graph")


def _pair(a: int, b: int):
    return (a, b) if a < b else (b, a)


def _nodes(ctx) -> list:
    return [dict(r) for r in ctx.db.query(
        "SELECT id, kind, title, ref FROM knowledge_items ORDER BY kind, title, id")]


def build_graph(ctx, tag_group_cap: int = 50, include_runtime: bool = False,
                tools=None, procs=None, events_limit: int = 50) -> dict:
    """Build {nodes, edges, stats}. Base: knowledge_items + link/tag edges (one undirected edge
    per pair; link wins over tag). With include_runtime: + tool/process/event nodes and real
    edges (project→tool requires, app→process runs, process→project in, event→app launch).
    Sources injectable (tools/procs) for tests; else derived from ctx with try/except.
    Returns honest empty graph for empty DB."""
    nodes = _nodes(ctx)
    node_ids = {n["id"] for n in nodes}
    pair_info: dict = {}   # pair -> {"link_kinds": [...], "tags": set()}

    def info_for(pair):
        return pair_info.setdefault(pair, {"link_kinds": [], "tags": set()})

    for r in ctx.db.query("SELECT from_item, to_item, kind FROM knowledge_links"):
        f, t = r["from_item"], r["to_item"]
        if f in node_ids and t in node_ids and f != t:
            info_for(_pair(f, t))["link_kinds"].append(r["kind"] or "related")

    skipped = 0
    by_tag: dict = {}
    for r in ctx.db.query("SELECT it.tag_id, it.item_id, t.name FROM knowledge_item_tags it "
                          "JOIN knowledge_tags t ON t.id=it.tag_id"):
        by_tag.setdefault(r["tag_id"], {"name": r["name"], "items": set()})["items"].add(r["item_id"])
    for tag_id, data in by_tag.items():
        ids = sorted(i for i in data["items"] if i in node_ids)
        if len(ids) < 2:
            continue
        if len(ids) > tag_group_cap:
            skipped += 1                    # честный пропуск больших групп (без O(n²) взрыва)
            continue
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                info_for(_pair(ids[i], ids[j]))["tags"].add(data["name"])

    edges = []
    for (a, b), info in sorted(pair_info.items()):
        if info["link_kinds"]:
            relation, detail = "link", ", ".join(sorted(set(info["link_kinds"])))
        else:
            relation, detail = "tag", ", ".join(sorted(info["tags"]))
        edges.append({"from": a, "to": b, "relation": relation, "detail": detail})

    if include_runtime:
        nodes, edges = _add_runtime(ctx, nodes, edges, tools, procs, events_limit)

    # дедуп рёбер по (from, to, relation) — смешанные id (int knowledge + str runtime)
    seen, deduped = set(), []
    for e in edges:
        key = (e["from"], e["to"], e["relation"])
        if key not in seen:
            seen.add(key)
            deduped.append(e)
    edges = deduped

    n_links = sum(1 for e in edges if e["relation"] == "link")
    n_tags = sum(1 for e in edges if e["relation"] == "tag")
    by_kind: dict = {}
    for n in nodes:
        by_kind[n["kind"]] = by_kind.get(n["kind"], 0) + 1
    relations: dict = {}
    for e in edges:
        relations[e["relation"]] = relations.get(e["relation"], 0) + 1
    return {"nodes": nodes, "edges": edges,
            "stats": {"nodes": len(nodes), "edges": len(edges), "links": n_links,
                      "tag_edges": n_tags, "skipped_tag_groups": skipped,
                      "by_kind": by_kind, "relations": relations}}


def _add_runtime(ctx, nodes, edges, tools, procs, events_limit):
    """Add tool/process/event nodes + real edges. Sources injected or derived from ctx
    (detect_all/detect_msvc, monitor.latest_procs, activity_log, AppStore/ProjectStore).
    Every source is try/except-guarded: an unavailable source yields no nodes, never a crash."""
    import os
    import re

    # ---- tools (detected development tools) ----
    if tools is None:
        try:
            from nexus.adapters.development import detect_all, detect_msvc
            tools = detect_all()
            msvc = detect_msvc()
            if msvc.get("found"):
                tools = list(tools) + [msvc]
        except Exception:
            tools = []
    found_tools = [t for t in tools if t.get("found")]
    tools_by_id = {t["id"]: t for t in found_tools}
    tool_node_ids = set()
    for t in found_tools:
        tid = f"tool:{t['id']}"
        nodes.append({"id": tid, "kind": "tool", "title": t.get("title") or t["id"], "ref": tid})
        tool_node_ids.add(tid)
    # project → tool ("requires") via Dependency Intelligence, mapped by ref project:<id>
    try:
        from nexus.modules.project_station.store import ProjectStore
        from nexus.modules.dependency_intelligence.service import analyze_project
        msvc_found = any(t["id"] == "msvc" for t in found_tools)
        for proj in ProjectStore(ctx.db, ctx.config).list():
            ki = ctx.db.query("SELECT id FROM knowledge_items WHERE ref=?", (f"project:{proj['id']}",))
            if not ki:
                continue
            analysis = analyze_project(dict(proj), tools_by_id, msvc_found)
            for req in analysis["required"]:
                tid = f"tool:{req}"
                if tid in tool_node_ids:
                    edges.append({"from": ki[0]["id"], "to": tid, "relation": "requires", "detail": ""})
    except Exception:
        log.warning("project→tool edges unavailable", exc_info=True)

    # ---- processes (running, top-40 by rss) ----
    if procs is None:
        procs = list(getattr(ctx.monitor, "latest_procs", []) or []) if getattr(ctx, "monitor", None) else []
    procs = sorted(procs, key=lambda p: p.get("rss") or 0, reverse=True)[:40]
    try:
        from nexus.modules.application_hub.store import AppStore
        apps = [dict(a) for a in AppStore(ctx.db, ctx.config).list()]   # sqlite3.Row → dict (у Row нет .get)
    except Exception:
        apps = []
    apps_by_path = {os.path.normcase(a["path"]): a["id"] for a in apps if a.get("path")}
    apps_by_name = {a["name"].lower(): a["id"] for a in apps if a.get("name")}
    try:
        from nexus.modules.project_station.store import ProjectStore
        projects = ProjectStore(ctx.db, ctx.config).list()
    except Exception:
        projects = []
    proj_paths = [(os.path.normcase(p["path"]), p["id"]) for p in projects if p.get("path")]
    for pr in procs:
        pid = pr.get("pid")
        if pid is None:
            continue
        nid = f"proc:{pid}"
        nodes.append({"id": nid, "kind": "process", "title": pr.get("name") or f"PID {pid}", "ref": nid})
        exe = pr.get("exe") or ""
        if not exe:
            continue
        nexe = os.path.normcase(exe)
        app_id = apps_by_path.get(nexe)
        if app_id:                                   # app → process ("runs")
            ki = ctx.db.query("SELECT id FROM knowledge_items WHERE ref=?", (f"app:{app_id}",))
            if ki:
                edges.append({"from": ki[0]["id"], "to": nid, "relation": "runs", "detail": ""})
        for ppath, proj_id in proj_paths:            # process → project ("in") by path prefix
            if nexe.startswith(ppath.rstrip("\\") + "\\"):
                ki = ctx.db.query("SELECT id FROM knowledge_items WHERE ref=?", (f"project:{proj_id}",))
                if ki:
                    edges.append({"from": nid, "to": ki[0]["id"], "relation": "in", "detail": ""})
                break

    # ---- events (recent activity_log) ----
    try:
        events = [dict(r) for r in ctx.db.query(
            "SELECT id, ts, action, source FROM activity_log ORDER BY id DESC LIMIT ?", (events_limit,))]
    except Exception:
        events = []
    for ev in events:
        nid = f"event:{ev['id']}"
        nodes.append({"id": nid, "kind": "event", "title": (ev["action"] or "")[:48], "ref": nid})
        m = re.match(r"^launch\s+(.+)$", ev["action"] or "", re.IGNORECASE)
        if m:                                        # event → app ("launch") by name
            app_id = apps_by_name.get(m.group(1).strip().lower())
            if app_id:
                ki = ctx.db.query("SELECT id FROM knowledge_items WHERE ref=?", (f"app:{app_id}",))
                if ki:
                    edges.append({"from": nid, "to": ki[0]["id"], "relation": "launch", "detail": ""})
    return nodes, edges


def related(ctx, item_id: int) -> list:
    """Neighbours of an entity (undirected): via explicit links and shared tags.
    Empty for an isolated node or a nonexistent id (honest, no crash)."""
    graph = build_graph(ctx)
    titles = {n["id"]: n["title"] for n in graph["nodes"]}
    out = []
    for e in graph["edges"]:
        if e["from"] == item_id:
            out.append({"neighbor_id": e["to"], "neighbor_title": titles.get(e["to"], ""),
                        "relation": e["relation"], "detail": e["detail"]})
        elif e["to"] == item_id:
            out.append({"neighbor_id": e["from"], "neighbor_title": titles.get(e["from"], ""),
                        "relation": e["relation"], "detail": e["detail"]})
    return out


def stats(ctx) -> dict:
    return build_graph(ctx)["stats"]
