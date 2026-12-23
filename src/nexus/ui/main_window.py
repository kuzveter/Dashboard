import logging
from datetime import datetime

from PySide6.QtCore import QPoint, QByteArray, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QMenu, QSystemTrayIcon, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from nexus.core import module_registry as reg
from nexus.core.commands import build_default_registry, log_command
from nexus.core.control import CommandRouter
from nexus.core.search import global_search
from nexus.ui.components.command_palette import CommandPalette
from nexus.ui.components.common import confirm
from nexus.ui.components.search_popup import GlobalSearchBox, SearchPopup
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
from nexus.ui.pages.nexus_memory_page import NexusMemoryPage
from nexus.ui.pages.entity_graph_page import EntityGraphPage
from nexus.ui.pages.storage_intelligence_page import StoragePage
from nexus.ui.pages.developer_center_page import DeveloperCenterPage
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
        self.setAttribute(Qt.WA_DeleteOnClose)   # NEX-10: close() возвращает дерево окна (страницы/tray/таймеры) через deleteLater — без накопления между тестами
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
        self.search_popup = SearchPopup(self)
        self.search = GlobalSearchBox(self.search_popup)
        self.search.setPlaceholderText("Поиск: разделы, программы, проекты, AI, закладки, настройки…")
        self.search.setMaximumWidth(420)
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
        self.nav.set_order(ctx.config.get("nav_order") or [])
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
            "nexus_memory": lambda: NexusMemoryPage(ctx),
            "entity_graph": lambda: EntityGraphPage(ctx),
            "storage_intelligence": lambda: StoragePage(ctx),
            "developer_center": lambda: DeveloperCenterPage(ctx),
            "plugin_manager": lambda: PluginManagerPage(ctx),
            "settings": lambda: SettingsPage(ctx, self.apply_theme, on_nav_order=self.nav.set_order),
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

        # Command Palette (Ctrl+K, spec 3.0 §6.8) — over the same action pipeline as global search
        self.router = CommandRouter(ctx, self)          # NEXUS CONTROL v1 (spec §6.18)
        self.palette = CommandPalette(self, ctx, build_default_registry(ctx, self))
        self.palette.router = self.router
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.palette.open_)

        self._quit = False
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else QApplication.style().standardIcon(QApplication.style().StandardPixmap.SP_ComputerIcon), self)
            menu = QMenu()
            menu.addAction("Показать NEXUS DESK", self._restore)
            menu.addAction("Состояние компьютера", lambda: (self._restore(), self.show_page("command_center")))
            menu.addAction("Открыть мониторинг", lambda: (self._restore(), self.show_page("system_monitor")))
            menu.addAction("Открыть AI Center", lambda: (self._restore(), self.show_page("ai_center")))
            menu.addAction("Настройки", lambda: (self._restore(), self.show_page("settings")))
            qa = menu.addMenu("Быстрые действия")
            try:
                for a in self.ctx.apps.recent(5):
                    qa.addAction(a["name"], lambda checked=False, aid=a["id"]: self.ctx.apps.launch(aid))
            except Exception:
                log.warning("quick actions unavailable")
            menu.addSeparator()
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
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._do_search)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        mon.sample_ready.connect(self._on_sample)
        self._tick()

    def _tick(self):
        self.clock.setText(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        try:
            svc = self.ctx.services.status()
            running = sum(1 for s in svc if s["state"] == "RUNNING")
            self.status.setText(f"v2.0.0-dev · БД v{self.ctx.db.version()} · сервисы {running}/{len(svc)} · данные: {self.ctx.data_dir}")
        except Exception:
            pass

    def _on_sample(self, s):
        if self.ctx.closed:
            return  # context shut down (e.g. window closed while a leaked sample was queued)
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

    def _do_search(self):
        try:
            self.search_popup.show_results(global_search(self.ctx, self.search.text()))
        except Exception:
            log.exception("global search failed")

    def _search(self):
        res = self.search_popup.current_result() if self.search_popup.isVisible() else None
        if res:
            self.run_search_action(res)
            return
        q = self.search.text().strip().lower()
        for m in reg.MODULES:
            if q and (q in m.title.lower() or q in m.description.lower() or q in m.id):
                self.show_page(m.id)
                return
        self.status.setText(f"Ничего не найдено по запросу «{q}»")

    def run_search_action(self, res: dict):
        kind, val = res["action"]
        if kind == "page":
            self._restore()
            self.show_page(val)
        elif kind == "launch_app":
            name = f"#{val}"
            try:
                rows = self.ctx.db.query("SELECT name FROM applications WHERE id=?", (val,))
                if rows:
                    name = rows[0]["name"]
            except Exception:
                log.exception("failed to resolve app name for gate")
            # PermissionGate: EXECUTE_APPLICATION is journaled even in non-interactive contexts (review fix 1)
            if not self.ctx.permissions.request("EXECUTE_APPLICATION", f"Запуск {name}", source="ui"):
                self.status.setText(f"Запуск {name} отклонён")
                return
            try:
                self.ctx.apps.launch(val)
            except Exception as e:
                self.status.setText(f"Запуск не удался: {e}")
        elif kind == "open_path":
            from nexus.adapters import platform_utils as pu
            try:
                pu.open_path(val)
            except Exception as e:
                self.status.setText(f"Не удалось открыть: {e}")
        elif kind == "search":
            try:
                results = global_search(self.ctx, val)
            except Exception:
                log.exception("palette search failed")
                results = []
            if results:
                self._restore()
                self.search_popup.show_results(results)
            else:
                self.status.setText(f"Ничего не найдено по запросу «{val}»")
        elif kind == "run_automation":
            # NEXUS CONTROL v2: запуск рабочего окружения — опасное действие, confirm до выполнения
            from nexus.modules.automation_center import service as auto
            name = f"#{val}"
            try:
                rows = self.ctx.db.query("SELECT name FROM automation_profiles WHERE id=?", (val,))
                if rows:
                    name = rows[0]["name"]
            except Exception:
                log.exception("failed to resolve automation name")
            if not confirm(self, "Автоматизация",
                           f"Запустить сценарий «{name}»? Действия — из белого списка: запуск программ, открытие папок/проектов/IDE/терминала, резервная копия, уведомление, проверка системы. "
                           f"Запуск программ журналируется; пошаговых запросов разрешения не будет."):
                self.status.setText(f"Сценарий «{name}» отменён")
                log_command(self.ctx, "run_automation", name, "CANCELLED", "пользователь отклонил запуск")
                return

            def on_result(res):
                ok_n = sum(1 for r in res["results"] if r["ok"])
                self.status.setText(f"Сценарий «{res['name']}»: {ok_n}/{len(res['results'])} шагов выполнено")

            def on_error(msg):
                self.status.setText(f"Ошибка сценария: {msg}")

            self.ctx.workers.submit(auto.run_profile, on_result, on_error, self.ctx, val)
            self.status.setText(f"Сценарий «{name}» выполняется…")
        elif kind == "plugin_command":
            # расширенные плагины: команда активного плагина — в пуле (хендлер может быть медленным,
            # не блокируем GUI; гейт внутри PluginManager.run_command)
            pid, _, cid = val.partition(":")

            def on_result(res):
                self.status.setText(f"Плагин {pid}: {res.get('result')}" if res.get("ok")
                                    else f"Плагин {pid}: {res.get('error', 'ошибка')}")

            self.ctx.workers.submit(self.ctx.plugins.run_command, on_result,
                                    lambda e: self.status.setText(f"Плагин {pid}: {e}"), pid, cid)
            self.status.setText(f"Плагин {pid}: выполняется…")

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
