"""Elevation probe and the centralized permission gate (spec 2.0 §25).
Dangerous actions go through PermissionGate.request(); every decision is written to activity_log."""
import ctypes
import sys

CATEGORIES = (
    "READ_SYSTEM", "READ_FILES", "WRITE_FILES", "MANAGE_PROCESSES", "MANAGE_SERVICES",
    "MANAGE_STARTUP", "POWER_CONTROL", "NETWORK_CONTROL", "EXECUTE_APPLICATION", "EXECUTE_PLUGIN",
)


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class PermissionGate:
    """Single checkpoint for potentially dangerous operations.

    confirm=None  -> non-interactive context (tests, background tasks): action is allowed and logged.
    confirm=fn    -> fn(description) -> bool; False denies. The UI passes a dialog callable.
    """

    def __init__(self, db):
        self.db = db

    def request(self, category: str, description: str, confirm=None, source: str = "app") -> bool:
        if category not in CATEGORIES:
            raise ValueError(f"unknown permission category: {category}")
        ok = True if confirm is None else bool(confirm(description))
        self.db.log_activity(f"permission:{category}", ("granted: " if ok else "denied: ") + description, source)
        return ok
