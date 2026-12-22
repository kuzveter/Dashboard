"""Command Palette — Ctrl+K quick command dialog (spec 3.0 §6.8; plan Task 5).
Filters CommandRegistry entries, executes through MainWindow.run_search_action
(single execution point), logs every run to command_history."""
import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from nexus.core.commands import get_favorites, log_command, recent_commands, toggle_favorite

log = logging.getLogger("nexus.palette")


class CommandPalette(QDialog):
    def __init__(self, window, ctx, registry):
        super().__init__(window)
        self.window, self.ctx, self.registry = window, ctx, registry
        self._matches: list = []
        self.setModal(True)
        self.setWindowTitle("Command Palette")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Команда (Enter — выполнить, Esc — закрыть)…")
        self.filter_input.textChanged.connect(self._refill)
        top_row = QHBoxLayout()
        top_row.addWidget(self.filter_input, 1)
        self.fav_btn = QPushButton("★")
        self.fav_btn.setToolTip("В избранное / убрать выбранную команду")
        self.fav_btn.clicked.connect(self.toggle_favorite_current)
        top_row.addWidget(self.fav_btn)
        self.hist_btn = QPushButton("История")
        self.hist_btn.setToolTip("Показать историю команд (только чтение)")
        self.hist_btn.setCheckable(True)
        self.hist_btn.toggled.connect(self.toggle_history)
        top_row.addWidget(self.hist_btn)
        lay.addLayout(top_row)
        self._history_mode = False
        self._history_items: list = []
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda *_: self.execute_current())
        # itemClicked НАМЕРНО не подключён: одиночный клик только выбирает (иначе нельзя выбрать,
        # не выполнив) — execution по Enter/double-click (itemActivated) — cleanup
        lay.addWidget(self.list, 1)
        self.status_line = QLabel("Ctrl+K — палитра команд")
        self.status_line.setObjectName("muted")
        lay.addWidget(self.status_line)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.reject)
        QShortcut(QKeySequence(Qt.Key_Return), self, activated=self.execute_current)
        QShortcut(QKeySequence(Qt.Key_Enter), self, activated=self.execute_current)

    # ---- API used by tests and MainWindow
    def open_(self) -> None:
        self.filter_input.clear()
        self._refill()
        self.filter_input.setFocus()
        self.show()

    def matches_count(self) -> int:
        return len(self._matches)

    def select_command(self, command_id: str) -> None:
        for row, cmd in enumerate(self._matches):
            if cmd.id == command_id:
                self.list.setCurrentRow(row)
                return

    def current_command(self):
        row = self.list.currentRow()
        return self._matches[row] if 0 <= row < len(self._matches) else None

    def has_router_fallback(self) -> bool:
        return bool(getattr(self, "_fallback_text", ""))

    def execute_current(self) -> None:
        if self._history_mode:
            self.status_line.setText("Просмотр истории (только чтение). Снимите «История», чтобы выполнить команду.")
            return
        cmd = self.current_command()
        if cmd is None:
            if self.has_router_fallback():
                self.execute_router(self._fallback_text)
            return
        try:
            action = cmd.handler(self.ctx, self.window)
        except Exception as e:
            log_command(self.ctx, "palette", cmd.id, "FAILED", str(e))
            self.status_line.setText(f"Ошибка: {e}")
            return
        log_command(self.ctx, "palette", cmd.id, "DONE")
        if action[0] == "theme_toggle":
            self.reject()          # тема уже применена handler'ом
            return
        self.reject()
        self.window.run_search_action({"action": action})

    def execute_router(self, text: str) -> None:
        """NEXUS CONTROL fallback — route() runs OFF the GUI thread (version queries probe CLIs
        and can be slow); the result is delivered back on the GUI thread. route() journals the
        outcome itself (no double-logging here)."""
        router = getattr(self, "router", None)
        if router is None:
            self.status_line.setText("Команда не распознана.")
            return

        def done(result):
            if result["status"] == "DONE" and result.get("action"):
                self.reject()
                self.window.run_search_action({"action": result["action"]})
            else:
                self.status_line.setText(result["text"] or "Команда не распознана.")

        self.status_line.setText("Обрабатываю команду…")
        self.ctx.workers.submit(lambda: router.route(text), done, lambda e: self.status_line.setText(f"Ошибка: {e}"))

    # ---- internals
    def _plugin_commands(self) -> list:
        """Commands offered by active plugins, as Command-compatible entries (category «Плагин»)."""
        try:
            from nexus.core.commands import Command
            out = []
            for c in self.ctx.plugins.active_commands():
                if not c.get("title"):
                    continue
                out.append(Command(
                    id=f"plugin:{c['plugin_id']}:{c['command_id']}", title=c["title"], category="Плагин",
                    handler=lambda ctx_, window_, pid=c["plugin_id"], cid=c["command_id"]: ("plugin_command", f"{pid}:{cid}"),
                    keywords="плагин " + (c["title"] or "").lower()))
            return out
        except Exception:
            log.exception("failed to load plugin commands for palette")
            return []

    def _refill(self) -> None:
        if self._history_mode:
            self._fill_history()
            return
        q = self.filter_input.text().strip().lower()
        self._matches = [c for c in (self.registry.all() + self._plugin_commands())
                         if not q or q in c.title.lower() or q in c.id.lower() or q in (c.keywords or "").lower()]
        favs = get_favorites(self.ctx)
        self._matches.sort(key=lambda c: 0 if c.id in favs else 1)   # stable: избранное наверх
        self.list.clear()
        for c in self._matches:
            prefix = "★ " if c.id in favs else ""
            QListWidgetItem(f"{prefix}[{c.category}] {c.title}", self.list)
        if self._matches:
            self.list.setCurrentRow(0)
        self._fallback_text = q if (not self._matches and q) else ""
        if self._fallback_text:
            QListWidgetItem(f"Выполнить: «{self._fallback_text}» (NEXUS CONTROL)", self.list)
            self.list.setCurrentRow(0)

    def _fill_history(self) -> None:
        self._matches = []
        self._fallback_text = ""
        self._history_items = recent_commands(self.ctx, 20)
        self.list.clear()
        for h in self._history_items:
            QListWidgetItem(f"{h['ts']} — {h['command']} ({h['status']})", self.list)
        if self.list.count():
            self.list.setCurrentRow(0)

    def toggle_history(self, checked=None) -> None:
        self._history_mode = bool(checked) if checked is not None else not self._history_mode
        self._refill()

    def toggle_favorite_current(self) -> None:
        cmd = self.current_command()
        if cmd is None or self._history_mode:
            self.status_line.setText("Выберите команду для избранного.")
            return
        now = toggle_favorite(self.ctx, cmd.id)
        self.status_line.setText(("В избранном: " if now else "Убрано из избранного: ") + cmd.title)
        self._refill()
