"""NEXUS MEMORY auto-sync — seeds knowledge_items from existing local catalogs
(applications, projects, AI models) so the KB has real references from day one.
Idempotent: upserts by ref, never duplicates; source is always 'auto' (plan Task 3)."""
import logging

log = logging.getLogger("nexus.memory.sync")


def sync_references(store, apps, projects, ai) -> dict:
    result = {"apps": 0, "projects": 0, "models": 0}
    try:
        rows = [dict(r) for r in apps.list()][:1000]   # sqlite3.Row не имеет .get (review fix 1)
    except Exception as e:
        log.warning("apps catalog unavailable: %s", e)
        rows = []
    for row in rows:
        if _upsert(store, f"app:{row['id']}", "app", row.get("name") or "", row.get("path") or ""):
            result["apps"] += 1
    try:
        rows = [dict(r) for r in projects.list()][:1000]
    except Exception as e:
        log.warning("projects catalog unavailable: %s", e)
        rows = []
    for row in rows:
        if _upsert(store, f"project:{row['id']}", "project", row.get("name") or "", row.get("path") or ""):
            result["projects"] += 1
    try:
        rows = [dict(r) for r in ai.models()][:1000]
    except Exception as e:
        log.warning("ai models unavailable: %s", e)
        rows = []
    for row in rows:
        name = row.get("name") or ""
        if name:
            if _upsert(store, f"model:{name}", "ai_model", name, row.get("path") or ""):
                result["models"] += 1
    return result


def _upsert(store, ref: str, kind: str, title: str, path: str) -> bool:
    try:
        existing = store.find_by_ref(ref)
        if existing is None:
            store.add_item(kind, title, path=path, ref=ref, source="auto")
            return True
        if existing["title"] != title or existing["path"] != path:
            store.update_item(existing["id"], title=title, path=path)   # путь тоже персистится (review fix 2)
            return True
        return False
    except Exception:
        log.exception("knowledge upsert failed for ref %s", ref)
        return False
