"""Global search service (spec 2.0 §21). Sources: module registry, application catalog, projects,
AI tools/models, bookmarks, settings keys — all local stores, no disk-wide scanning. Failures of
one source never break the search."""
from nexus.core.module_registry import MODULES


def global_search(ctx, query: str, limit: int = 40) -> list[dict]:
    q = (query or "").strip().lower()
    if not q:
        return []
    out: list[dict] = []

    def add(category: str, title: str, detail: str, action: tuple) -> None:
        out.append({"category": category, "title": title, "detail": detail or "", "action": action})

    for m in MODULES:
        if q in m.title.lower() or q in m.description.lower() or q in m.id.lower():
            add("Раздел", m.title, m.description, ("page", m.id))

    try:
        for row in ctx.apps.list(search=q)[:8]:
            a = dict(row)
            add("Программа", a["name"], a.get("path") or "", ("launch_app", a["id"]))
    except Exception:
        pass
    try:
        for row in ctx.projects.list(search=q)[:8]:
            p = dict(row)
            add("Проект", p["name"], p.get("path") or "", ("open_path", p.get("path")))
    except Exception:
        pass
    try:
        for row in ctx.ai.tools():
            t = dict(row)
            if q in (t.get("name") or "").lower():
                add("AI-инструмент", t["name"], t.get("path") or "", ("page", "ai_center"))
    except Exception:
        pass
    try:
        for row in ctx.ai.models():
            m2 = dict(row)
            if q in (m2.get("name") or "").lower():
                add("AI-модель", m2["name"], m2.get("path") or "", ("page", "ai_center"))
    except Exception:
        pass
    try:
        for b in ctx.bookmarks.list():
            b = dict(b)
            title = b.get("title") or b.get("path") or ""
            if q in title.lower() or q in (b.get("path") or "").lower():
                add("Закладка", title, b.get("path") or "", ("open_path", b.get("path")))
    except Exception:
        pass
    try:
        for k, v in ctx.config.data.items():
            if q in k.lower():
                add("Настройка", k, str(v), ("page", "settings"))
    except Exception:
        pass
    try:
        from nexus.modules.nexus_memory.store import KnowledgeStore
        for row in KnowledgeStore(ctx.db).items(search=q, limit=5):
            add("Знание", row["title"], row.get("path") or "", ("page", "nexus_memory"))
    except Exception:
        pass
    try:
        from nexus.modules.nexus_memory.indexer import FileIndexer
        for row in FileIndexer(ctx.db).search_files(q, limit=5):
            add("Файл (индекс)", row["name"], row["path"], ("open_path", row["path"]))
    except Exception:
        pass
    return out[:limit]
