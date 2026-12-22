"""Plugin Manager page (spec 2.0 Module 14). Real lifecycle over core.plugin_manager: discovery,
validation, activation behind EXECUTE_PLUGIN confirmation, permission grant/revoke per plugin."""
import logging
import os

from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from nexus.core.plugin_manager import PluginError
from nexus.ui.components.common import (button_row, confirm, error, fill_table, info, make_table, selected_data)
from nexus.ui.pages.base import BasePage

log = logging.getLogger("nexus.ui.plugins")


class PluginManagerPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Plugin Manager")
        self.ctx = ctx
        self.pm = ctx.plugins
        self.layout_.addLayout(button_row(
            ("Сканировать каталог", self.scan), ("Активировать", self.activate), ("Деактивировать", self.deactivate),
            ("Разрешения…", self.permissions_dialog), ("Ошибки каталога", self.show_errors), ("Открыть каталог", self.open_dir)))
        self.table = make_table(["ID", "Название", "Версия", "Состояние", "Загружен", "Права"])
        self.layout_.addWidget(self.table, 1)
        # extended plugins: what the selected plugin provides (commands / data sources / widgets)
        self.layout_.addWidget(QLabel("Предоставляет плагина (выберите плагин):"))
        self.provides_t = make_table(["Тип", "Имя", "Permission"])
        self.provides_t.setMaximumHeight(140)
        self.layout_.addWidget(self.provides_t)
        self.layout_.addLayout(button_row(("Выполнить / Показать", self.run_or_show)))
        self.provides_out = QPlainTextEdit()
        self.provides_out.setReadOnly(True)
        self.provides_out.setMaximumHeight(90)
        self.layout_.addWidget(self.provides_out)
        self._provides_pid = None
        self.table.itemSelectionChanged.connect(self.load_provides)
        self.status = QLabel(f"Каталог плагинов: {self.pm.dir}")
        self.status.setObjectName("muted")
        self.layout_.addWidget(self.status)
        self.reload()

    def reload(self) -> None:
        states = self.pm.status()
        rows = [[s["plugin_id"], s["name"], s["version"] or "—", s["state"], "да" if s["loaded"] else "нет",
                 ", ".join(s["permissions"]) or "—"] for s in states]
        fill_table(self.table, rows, user_data=[s["plugin_id"] for s in states])

    def _selected(self):
        pid = selected_data(self.table)
        if pid is None:
            info(self, "NEXUS DESK", "Выберите плагин в таблице.")
        return pid

    def scan(self) -> None:
        msg = self.pm.discover_and_register()
        self.reload()
        info(self, "NEXUS DESK", msg)

    def activate(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        if pid in self.pm.loaded:
            info(self, "NEXUS DESK", f"Плагин {pid} уже активен.")
            return
        confirm_fn = lambda desc: confirm(self, "Активация плагина", desc)
        try:
            state = self.pm.activate(pid, confirm=confirm_fn)
        except PluginError as e:
            error(self, str(e))
            self.reload()
            return
        self.reload()
        info(self, "NEXUS DESK", {"active": f"Плагин {pid} активирован.", "blocked": f"Активация {pid} отклонена."}.get(state, f"Состояние: {state}"))

    def deactivate(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        state = self.pm.deactivate(pid)
        self.reload()
        info(self, "NEXUS DESK", {"registered": f"Плагин {pid} деактивирован.", "not loaded": "Плагин не был активен."}.get(state, f"Состояние: {state}"))

    def permissions_dialog(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        row = self.pm._row(pid)
        if row is None:
            error(self, f"Плагин {pid} не зарегистрирован.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Права плагина {pid}")
        dl = QVBoxLayout(dlg)
        t = make_table(["Право", "Выдано"])
        self._fill_perms(t, row["id"])
        dl.addWidget(t)
        dl.addLayout(button_row(
            ("Выдать", lambda: self._toggle_perm(t, row["id"], 1, dlg, pid)),
            ("Отозвать", lambda: self._toggle_perm(t, row["id"], 0, dlg, pid)),
            ("Закрыть", dlg.accept)))
        dlg.resize(430, 300)
        dlg.exec()

    def _fill_perms(self, t, row_id) -> None:
        rows = self.ctx.db.query("SELECT permission,granted FROM plugin_permissions WHERE plugin_row_id=? ORDER BY permission", (row_id,))
        fill_table(t, [[r["permission"], "выдано" if r["granted"] else "нет"] for r in rows],
                   user_data=[r["permission"] for r in rows])

    def _toggle_perm(self, t, row_id, granted, dlg, pid) -> None:
        perm = selected_data(t)
        if perm is None:
            info(self, "NEXUS DESK", "Выберите право в таблице.")
            return
        if granted and not confirm(self, "Права плагина", f"Выдать плагину {pid} право {perm}?"):
            return
        self.ctx.db.execute("UPDATE plugin_permissions SET granted=? WHERE plugin_row_id=? AND permission=?", (granted, row_id, perm))
        self.ctx.db.log_activity(f"plugin:{pid}", f"permission {perm}: {'granted' if granted else 'revoked'}", "plugin_manager")
        self._fill_perms(t, row_id)
        self.reload()

    def show_errors(self) -> None:
        items = self.pm.discover()
        problems = [f"{i['dir'].name}: {'; '.join(i['errors'])}" for i in items if i["errors"]]
        info(self, "Ошибки каталога плагинов", "\n".join(problems) if problems else "Все манифесты корректны.")

    def open_dir(self) -> None:
        self.pm.dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(self.pm.dir)  # noqa: S606 - local app data dir
        else:
            info(self, "NEXUS DESK", str(self.pm.dir))

    def on_show(self) -> None:
        self.reload()

    # ---- extended plugins: commands / data sources / widgets of the selected plugin
    _KIND_LABELS = {"data": "данные", "widget": "виджет"}

    def load_provides(self) -> None:
        pid = selected_data(self.table)
        self._provides_pid = pid
        self.provides_out.setPlainText("")
        if pid is None:
            fill_table(self.provides_t, [], user_data=[])
            return
        rows, udata = [], []
        for c in self.pm.commands_for(pid):
            rows.append(["команда", c["command_id"], c["permission"] or "—"])
            udata.append(("command", c["command_id"]))
        for p in self.pm.providers_for(pid):
            rows.append([self._KIND_LABELS.get(p["kind"], p["kind"]), p["name"], "—"])
            udata.append((p["kind"], p["name"]))
        fill_table(self.provides_t, rows, user_data=udata)

    def run_or_show(self) -> None:
        sel = selected_data(self.provides_t)
        pid = self._provides_pid
        if sel is None or pid is None:
            info(self, "NEXUS DESK", "Выберите плагин и то, что он предоставляет.")
            return
        kind, name = sel
        if kind == "command":
            res = self.pm.run_command(pid, name)
            self.provides_out.setPlainText(f"Результат: {res['result']}" if res["ok"] else f"Ошибка: {res['error']}")
        else:
            res = self.pm.read_provider(pid, name)
            self.provides_out.setPlainText(self._fmt_data(res["data"]) if res["ok"] else f"Ошибка: {res['error']}")

    @staticmethod
    def _fmt_data(data) -> str:
        try:
            if isinstance(data, list) and data and isinstance(data[0], (tuple, list)):
                return "\n".join(f"{a}: {b}" for a, b in data)
            if isinstance(data, (dict, list)):
                import json
                return json.dumps(data, ensure_ascii=False, indent=1)
            return str(data)
        except (TypeError, ValueError):
            return repr(data)          # не-сериализуемое/кривые данные — честно через repr (review fix 1)
