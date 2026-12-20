import logging
from datetime import datetime

from PySide6.QtCore import QByteArray, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QMenu, QSystemTrayIcon, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from nexus.core import module_registry as reg
from nexus.ui.navigation import NavigationPanel
from nexus.ui.pages.base import NotImplementedPage
from nexus.ui.pages.ai_center_page import AiCenterPage
from nexus.ui.pages.analytics_page import AnalyticsPage
from nexus.ui.pages.application_hub_page import ApplicationHubPage
from nexus.ui.pages.automation_center_page import AutomationCenterPage
from nexus.ui.pages.backup_center_page import BackupCenterPage
from nexus.ui.pages.command_center_page import CommandCenterPage
from nexus.ui.pages.file_commander_page import FileCommanderPage
from nexus.ui.pages.hardware_center_page import HardwareCenterPage
from nexus.ui.pages.intelligence_page import IntelligencePage
from nexus.ui.pages.notifications_page import NotificationsPage
from nexus.ui.pages.plugin_manager_page import PluginManagerPage
from nexus.ui.pages.project_station_page import ProjectStationPage
from nexus.ui.pages.settings_page import SettingsPage
from nexus.ui.pages.system_monitor_page import SystemMonitorPage
from nexus.ui.pages.windows_control_page import WindowsControlPage
from nexus.ui.theme_manager import stylesheet

log = logging.getLogger("nexus.ui")


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle("NEXUS DESK")
        self.resize(1280, 800)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QFrame()
        top.setObjectName("topBar")
        tl = QHBoxLayout(top)
        title = QLabel("NEXUS DESK")
        title.setObjectName("h1")
        tl.addWidget(title)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по разделам…")
        self.search.setMaximumWidth(360)
        self.search.returnPressed.connect(self._search)
        tl.addWidget(self.search)
        tl.addStretch(1)
        self.health = QLabel("Система: ожидание…")
        tl.addWidget(self.health)
        self.bell = QPushButton("🔔 0")
        self.bell.setToolTip("Центр уведомлений")
        self.bell.clicked.connect(lambda: self.show_page("notifications"))
        tl.addWidget(self.bell)
        self.clock = QLabel()
        tl.addWidget(self.clock)
        outer.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(0)
        self.nav = NavigationPanel(bool(ctx.config.get("nav_collapsed")))
        body.addWidget(self.nav)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)

        sb = QFrame()
        sb.setObjectName("statusBar")
        sl = QHBoxLayout(sb)
        sl.setContentsMargins(10, 2, 10, 2)
        self.status = QLabel(f"БД v{ctx.db.version()} · данные: {ctx.data_dir}")
        self.status.setObjectName("muted")
        sl.addWidget(self.status)
        outer.addWidget(sb)

        self.pages: dict[str, QWidget] = {}
        mon = ctx.monitor or ctx.start_monitor()
        factories = {
            "command_center": lambda: CommandCenterPage(ctx, self.show_page),
            "system_monitor": lambda: SystemMonitorPage(ctx),
            "application_hub": lambda: ApplicationHubPage(ctx),
            "project_station": lambda: ProjectStationPage(ctx),
            "ai_center": lambda: AiCenterPage(ctx),
            "file_commander": lambda: FileCommanderPage(ctx),
            "windows_control": lambda: WindowsControlPage(ctx),
            "digital_analytics": lambda: AnalyticsPage(ctx),
            "system_intelligence": lambda: IntelligencePage(ctx),
            "hardware_center": lambda: HardwareCenterPage(ctx),
            "backup_center": lambda: BackupCenterPage(ctx),
            "automation_center": lambda: AutomationCenterPage(ctx),
            "notifications": lambda: NotificationsPage(ctx),
            "plugin_manager": lambda: PluginManagerPage(ctx),
            "settings": lambda: SettingsPage(ctx, self.apply_theme),
        }
        for m in reg.MODULES:
            factory = factories.get(m.id)
            try:
                page = factory() if factory else NotImplementedPage(m)
            except Exception as e:   # one broken module must not take the app down
                log.exception("page %s failed to build", m.id)
                ctx.bus.publish("app_error", f"page {m.id}: {e}")
                page = NotImplementedPage(m)
            self.pages[m.id] = page
            self.stack.addWidget(page)
        self.nav.page_selected.connect(self.show_page)

        self._quit = False
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else QApplication.style().standardIcon(QApplication.style().StandardPixmap.SP_ComputerIcon), self)
            menu = QMenu()
            menu.addAction("Показать", self._restore)
            menu.addAction("Выход", self._exit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda r: self._restore() if r == QSystemTrayIcon.Trigger else None)
        self.apply_theme()
        geo = ctx.config.get("window_geometry")
        if geo:
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        start = ctx.config.get("last_page") if ctx.config.get("restore_last_page") else ctx.config.get("start_page")
        self.show_page(start if start in self.pages else "command_center")

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        mon.sample_ready.connect(self._on_sample)
        self._tick()

    def _tick(self):
        self.clock.setText(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def _on_sample(self, s):
        n = self.ctx.notifier.unread()
        self.bell.setText(f"🔔 {n}")
        crit = any(f.severity == "critical" for f in self.ctx.monitor.findings.values())
        warn = bool(self.ctx.monitor.findings)
        self.health.setText("Система: " + ("КРИТИЧНО" if crit else "есть предупреждения" if warn else "норма") + f" · CPU {s['cpu']:.0f}% · RAM {s['ram']:.0f}%")

    def apply_theme(self):
        c = self.ctx.config
        QApplication.instance().setStyleSheet(stylesheet(c.get("theme"), c.get("accent"), int(c.get("font_size")), c.get("density")))

    def show_page(self, module_id: str):
        self.stack.setCurrentWidget(self.pages[module_id])
        self.nav.select(module_id)
        self.current_page = module_id
        if hasattr(self.pages[module_id], "on_show"):
            self.pages[module_id].on_show()

    def _search(self):
        q = self.search.text().strip().lower()
        for m in reg.MODULES:
            if q and (q in m.title.lower() or q in m.description.lower() or q in m.id):
                self.show_page(m.id)
                return
        self.status.setText(f"Ничего не найдено по запросу «{q}»")

    def _restore(self):
        self.showNormal(); self.activateWindow()

    def _exit(self):
        self._quit = True
        self.close()

    def closeEvent(self, e):
        if self.tray and self.ctx.config.get("close_to_tray") and not self._quit:
            e.ignore(); self.hide(); self.tray.show()
            return
        try:
            c = self.ctx.config
            c.set("last_page", getattr(self, "current_page", "command_center"), save=False)
            c.set("nav_collapsed", self.nav.collapsed, save=False)
            c.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode(), save=False)
            c.save()
        except Exception:
            log.exception("failed to save state on close")
        self.timer.stop()
        self.ctx.shutdown()
        super().closeEvent(e)
