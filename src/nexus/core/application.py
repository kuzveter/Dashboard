import logging
import sys

from nexus.core.config import Config, data_dir
from nexus.core.database import Database
from nexus.core.event_bus import EventBus
from nexus.core.logging import setup_logging
from nexus.core.workers import WorkerPool
from nexus.core.scheduler import Scheduler
from nexus.core.service_manager import ServiceManager
from nexus.core.plugin_manager import PluginManager
from nexus.modules.backup_center.service import register_scheduled as register_backup_schedules
from nexus.modules.automation_center.service import register_scheduled as register_automation
from nexus.modules.notifications.service import NotificationService

log = logging.getLogger("nexus.app")


class AppContext:
    """Shared services passed explicitly to UI and modules (no globals)."""

    def __init__(self, base=None, debug: bool = False):
        self.data_dir = base or data_dir()
        for sub in ("logs", "backups", "cache"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)
        setup_logging(self.data_dir / "logs", debug)
        self.config = Config(self.data_dir / "config.json")
        self.db = Database(self.data_dir / "nexus.db")
        if not self.db.integrity_ok():
            log.error("database integrity check failed")
        self.bus = EventBus()
        self.workers = WorkerPool()
        self.notifier = NotificationService(self.db, self.config, self.bus)
        self.monitor = None
        from nexus.modules.ai_center.store import AiStore
        from nexus.modules.application_hub.store import AppStore
        from nexus.modules.file_commander.service import Bookmarks
        from nexus.modules.project_station.store import ProjectStore
        self.apps = AppStore(self.db, self.config)
        self.projects = ProjectStore(self.db, self.config)
        self.ai = AiStore(self.db, self.config)
        self.bookmarks = Bookmarks(self.db)
        from nexus.modules.nexus_memory.store import KnowledgeStore
        from nexus.modules.nexus_memory.indexer import FileIndexer
        self.memory = KnowledgeStore(self.db)
        self.fileindex = FileIndexer(self.db)
        from nexus.core.permissions import PermissionGate
        self.permissions = PermissionGate(self.db)
        self.services = ServiceManager()
        self.scheduler = Scheduler(self)
        self.plugins = PluginManager(self)
        self.services.register("scheduler", start=self.scheduler.start, stop=self.scheduler.shutdown)
        self.services.register("plugins", start=self.plugins.discover_and_register)
        self.services.register("backup", start=lambda: register_backup_schedules(self))
        self.services.register("automation", start=lambda: register_automation(self))
        self.bus.subscribe("app_error", self._log_app_error)
        if self.config.load_error:
            log.warning("config was corrupt, defaults used: %s", self.config.load_error)
        self.db.log_activity("startup", "ok", "app")
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def _log_app_error(self, payload) -> None:
        self.notifier.add("app_error", "Ошибка приложения", str(payload), dedupe_key=f"err:{payload}", cooldown_s=300)

    def start_monitor(self):
        from nexus.modules.system_monitor.service import MonitorService
        self.monitor = MonitorService(self)
        self.monitor.start()
        return self.monitor

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.monitor and not self.monitor.stop():
            log.warning("monitor thread did not stop in time")
        self.services.stop_all()
        if not self.workers.shutdown():
            log.warning("workers did not finish in time")
        self.db.log_activity("shutdown", "ok", "app")
        self.db.close()


def run(argv) -> int:
    from PySide6.QtWidgets import QApplication
    from nexus.ui.main_window import MainWindow

    debug = "--debug" in argv
    app = QApplication(argv)
    ctx = AppContext(debug=debug)
    win = MainWindow(ctx)
    win.show()
    ctx.services.start_all()
    return app.exec()
