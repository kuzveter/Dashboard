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


def build_graph(ctx, tag_group_cap: int = 50) -> dict:
    """Build {nodes, edges, stats}. nodes = knowledge_items; edges = explicit links + shared tags
    (one undirected edge per pair; link wins over tag). Returns honest empty graph for empty DB."""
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

    n_links = sum(1 for e in edges if e["relation"] == "link")
    return {"nodes": nodes, "edges": edges,
            "stats": {"nodes": len(nodes), "edges": len(edges), "links": n_links,
                      "tag_edges": len(edges) - n_links, "skipped_tag_groups": skipped}}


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
