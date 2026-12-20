"""Command Palette — Ctrl+K quick command dialog (spec 3.0 §6.8; plan Task 5).
Filters CommandRegistry entries, executes through MainWindow.run_search_action
(single execution point), logs every run to command_history."""
import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QVBoxLayout)

from nexus.core.commands import log_command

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
        lay.addWidget(self.filter_input)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda *_: self.execute_current())
        self.list.itemClicked.connect(lambda *_: self.execute_current())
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
        """NEXUS CONTROL fallback (wired in plan Task 7)."""
        result = self.router.route(text) if getattr(self, "router", None) else {"status": "UNKNOWN", "text": "", "action": None}
        if result["status"] == "DONE" and result.get("action"):
            log_command(self.ctx, "nexus_control", text, "DONE")
            self.reject()
            self.window.run_search_action({"action": result["action"]})
        else:
            log_command(self.ctx, "nexus_control", text, result["status"], result["text"][:200])
            self.status_line.setText(result["text"] or "Команда не распознана.")

    # ---- internals
    def _refill(self) -> None:
        q = self.filter_input.text().strip().lower()
        self._matches = [c for c in self.registry.all()
                         if not q or q in c.title.lower() or q in c.id.lower() or q in (c.keywords or "").lower()]
        self.list.clear()
        for c in self._matches:
            QListWidgetItem(f"[{c.category}] {c.title}", self.list)
        if self._matches:
            self.list.setCurrentRow(0)
        self._fallback_text = q if (not self._matches and q) else ""
        if self._fallback_text:
            QListWidgetItem(f"Выполнить: «{self._fallback_text}» (NEXUS CONTROL)", self.list)
            self.list.setCurrentRow(0)
