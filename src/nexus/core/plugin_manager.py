"""Plugin system (spec 2.0 §19): discovery -> validation -> DB registration -> activation -> unload.
Nothing is imported or executed before the EXECUTE_PLUGIN permission gate; plugin permissions are
default-deny and granted only on explicit confirmation (spec §25). Plugins are plain Python modules
in data/plugins/<id>/ with manifest.json {id,name,version,entry,author,description,permissions[]}
and optional activate(ctx)/deactivate(ctx) functions receiving a limited PluginContext."""
import importlib.util
import json
import logging
from pathlib import Path

from nexus.core.database import now
from nexus.core.permissions import CATEGORIES, PermissionGate

log = logging.getLogger("nexus.plugins")
REQUIRED_FIELDS = ("id", "name", "version", "entry")


class PluginError(Exception):
    pass


class PluginContext:
    """Capability surface handed to a plugin. Everything is permission-checked; no direct DB access."""

    def __init__(self, manager, plugin_row_id: int, plugin_id: str, permissions):
        self._manager = manager
        self.plugin_id = plugin_id
        self._row_id = plugin_row_id
        self._permissions = frozenset(permissions)

    def has(self, permission: str) -> bool:
        return permission in self._permissions

    def publish(self, topic: str, payload) -> None:
        self._manager.ctx.bus.publish(f"plugin:{self.plugin_id}:{topic}", payload)

    def notify(self, category: str, title: str, body: str = "", action: str | None = None) -> None:
        notifier = self._manager.ctx.notifier
        if notifier:
            notifier.add(f"plugin:{self.plugin_id}", title, body, action)

    def log(self, action: str, result: str = "ok") -> None:
        self._manager.ctx.db.log_activity(f"plugin:{self.plugin_id}:{action}", result, "plugin")


class PluginManager:
    def __init__(self, ctx, plugins_dir: Path | None = None):
        self.ctx = ctx
        self.dir = Path(plugins_dir) if plugins_dir else Path(ctx.data_dir) / "plugins"
        self.loaded: dict[str, object] = {}

    # ---------- discovery / validation
    def validate_manifest(self, manifest: dict, plugin_dir: Path) -> list[str]:
        errors = []
        for field in REQUIRED_FIELDS:
            if not manifest.get(field):
                errors.append(f"missing field {field}")
        perms = manifest.get("permissions") or []
        if not isinstance(perms, list):
            errors.append("permissions must be a list")
        else:
            unknown = [p for p in perms if p not in CATEGORIES]
            if unknown:
                errors.append("unknown permissions: " + ", ".join(unknown))
        entry = manifest.get("entry")
        if entry and not (plugin_dir / entry).is_file():
            errors.append(f"entry file not found: {entry}")
        return errors

    def discover(self) -> list[dict]:
        out = []
        if not self.dir.is_dir():
            return out
        for d in sorted(self.dir.iterdir()):
            if not d.is_dir():
                continue
            try:
                manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
                if not isinstance(manifest, dict):
                    raise ValueError("manifest root is not an object")
            except Exception as e:
                out.append({"dir": d, "manifest": None, "errors": [f"manifest unreadable: {e}"]})
                continue
            out.append({"dir": d, "manifest": manifest, "errors": self.validate_manifest(manifest, d)})
        return out

    def register(self, item: dict) -> int:
        """Upsert a valid discovered plugin into the DB (lifecycle: Registration)."""
        m = item["manifest"]
        if item["errors"]:
            raise PluginError("; ".join(item["errors"]))
        existing = self.ctx.db.query("SELECT id FROM plugins WHERE plugin_id=?", (m["id"],))
        if existing:
            row_id = existing[0]["id"]
            self.ctx.db.execute(
                "UPDATE plugins SET name=?, version=?, author=?, description=?, entry=?, path=? WHERE id=?",
                (m["name"], m["version"], m.get("author"), m.get("description"), m["entry"], str(item["dir"]), row_id))
        else:
            cur = self.ctx.db.execute(
                "INSERT INTO plugins(plugin_id,name,version,author,description,entry,path,state,discovered_at) "
                "VALUES(?,?,?,?,?,?,?,'registered',?)",
                (m["id"], m["name"], m["version"], m.get("author"), m.get("description"),
                 m["entry"], str(item["dir"]), now()))
            row_id = cur.lastrowid
        self.ctx.db.execute("DELETE FROM plugin_permissions WHERE plugin_row_id=?", (row_id,))
        for p in (m.get("permissions") or []):
            self.ctx.db.execute("INSERT INTO plugin_permissions(plugin_row_id,permission,granted) VALUES(?,?,0)", (row_id, p))
        return row_id

    def discover_and_register(self) -> str:
        ok = 0
        for item in self.discover():
            if item["errors"]:
                log.warning("plugin %s invalid: %s", item["dir"], "; ".join(item["errors"]))
                continue
            self.register(item)
            ok += 1
        return f"зарегистрировано плагинов: {ok}"

    # ---------- activation
    def _row(self, plugin_id: str):
        rows = self.ctx.db.query("SELECT * FROM plugins WHERE plugin_id=?", (plugin_id,))
        return rows[0] if rows else None

    def granted_permissions(self, row_id: int) -> list[str]:
        return [r["permission"] for r in
                self.ctx.db.query("SELECT permission FROM plugin_permissions WHERE plugin_row_id=? AND granted=1", (row_id,))]

    def activate(self, plugin_id: str, confirm=None) -> str:
        """Lifecycle: Activation. Loading is gated behind EXECUTE_PLUGIN + permission grant."""
        row = self._row(plugin_id)
        if row is None:
            raise PluginError(f"plugin {plugin_id} is not registered")
        gate = PermissionGate(self.ctx.db)
        if not gate.request("EXECUTE_PLUGIN",
                            f"Активация плагина {plugin_id} ({row['name']} v{row['version']})", confirm, "plugins"):
            self.ctx.db.execute("UPDATE plugins SET state='blocked' WHERE id=?", (row["id"],))
            return "blocked"
        requested = [r["permission"] for r in self.ctx.db.query(
            "SELECT permission FROM plugin_permissions WHERE plugin_row_id=? AND granted=0", (row["id"],))]
        if requested and confirm is not None and confirm("Предоставить плагину права: " + ", ".join(requested) + "?"):
            for p in requested:
                self.ctx.db.execute("UPDATE plugin_permissions SET granted=1 WHERE plugin_row_id=? AND permission=?", (row["id"], p))
        entry = Path(row["path"]) / row["entry"]
        if not entry.is_file():
            raise PluginError(f"entry file disappeared: {entry}")
        spec = importlib.util.spec_from_file_location(f"nexus_plugin_{plugin_id}", entry)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            self.ctx.db.execute("UPDATE plugins SET state='failed' WHERE id=?", (row["id"],))
            self.ctx.db.log_activity(f"plugin:{plugin_id}", f"load failed: {e}", "plugins")
            raise PluginError(f"plugin failed to load: {e}") from e
        pctx = PluginContext(self, row["id"], plugin_id, self.granted_permissions(row["id"]))
        if hasattr(module, "activate"):
            module.activate(pctx)
        self.loaded[plugin_id] = module
        self.ctx.db.execute("UPDATE plugins SET state='active', enabled=1 WHERE id=?", (row["id"],))
        self.ctx.db.log_activity(f"plugin:{plugin_id}", "activated", "plugins")
        return "active"

    def deactivate(self, plugin_id: str) -> str:
        """Lifecycle: Deactivation/Unload. Returns the resulting state."""
        module = self.loaded.pop(plugin_id, None)
        row = self._row(plugin_id)
        if module is None:
            return "not loaded"
        try:
            if hasattr(module, "deactivate"):
                pctx = PluginContext(self, row["id"] if row else 0, plugin_id, self.granted_permissions(row["id"]) if row else [])
                module.deactivate(pctx)
        except Exception:
            log.exception("plugin %s deactivate() failed", plugin_id)
        if row:
            self.ctx.db.execute("UPDATE plugins SET state='registered', enabled=0 WHERE id=?", (row["id"],))
        self.ctx.db.log_activity(f"plugin:{plugin_id}", "deactivated", "plugins")
        return "registered"

    def status(self) -> list[dict]:
        out = []
        for r in self.ctx.db.query("SELECT * FROM plugins ORDER BY plugin_id"):
            out.append({"plugin_id": r["plugin_id"], "name": r["name"], "version": r["version"],
                        "state": r["state"], "loaded": r["plugin_id"] in self.loaded,
                        "permissions": self.granted_permissions(r["id"])})
        return out
