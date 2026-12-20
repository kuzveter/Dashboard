"""JSON configuration and user data paths (outside the install dir)."""
import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "theme": "GRAPHITE",
    "accent": "#4f8cff",
    "font_size": 10,
    "ui_scale": 1.0,
    "density": "comfortable",
    "nav_collapsed": False,
    "start_page": "command_center",
    "restore_last_page": True,
    "last_page": "command_center",
    "monitor_interval_ms": 1000,
    "history_limit_mb": 200,
    "analytics_enabled": True,
    "launch_history_enabled": True,
    "notifications_muted": [],
    "window_geometry": None,
    "close_to_tray": True,
    "history_days": 30,
    "nav_order": [],
}


def data_dir() -> Path:
    override = os.environ.get("NEXUS_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "NexusDesk"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "NexusDesk"
    for sub in ("", "logs", "backups", "cache"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


class Config:
    def __init__(self, path: Path):
        self.path = path
        self.data = dict(DEFAULTS)
        self.load_error: str | None = None
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("config root is not an object")
            self.data.update(loaded)
        except (OSError, ValueError) as e:
            self.load_error = str(e)
            try:  # keep corrupted file for the user, continue with defaults
                self.path.replace(self.path.with_suffix(".json.corrupt"))
            except OSError:
                pass

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value, save: bool = True) -> None:
        self.data[key] = value
        if save:
            self.save()
