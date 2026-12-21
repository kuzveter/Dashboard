"""Automation Center page (spec 2.0 Module 12). Scenario builder over the whitelisted action
kinds; runs execute in worker threads; unknown kinds are rejected by the store and the engine."""
import json
import logging

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QPushButton, QTableWidget, QVBoxLayout)

from nexus.modules.automation_center import service as auto
from nexus.ui.components.common import (button_row, confirm, error, fill_table, info, make_table, selected_data)
from nexus.ui.pages.base import BasePage

log = logging.getLogger("nexus.ui.automation")
TRIGGERS = [("manual", "Вручную"), ("interval", "Интервал (минуты)"), ("daily", "Ежедневно (ЧЧ:ММ)"),
            ("login", "При запуске NEXUS DESK")]


class ActionDialog(QDialog):
    FIELDS = {
        "launch_app": [("path", "Путь к программе")],
        "open_folder": [("path", "Каталог")],
        "open_project": [("path", "Путь проекта")],
        "open_vscode": [("path", "Каталог проекта")],
        "open_terminal": [("path", "Рабочий каталог")],
        "run_backup_profile": [("profile_id", "ID профиля резервного копирования")],
        "notify": [("title", "Заголовок"), ("body", "Текст уведомления")],
        "check_system": [("cpu_max", "Порог CPU, %"), ("ram_max", "Порог RAM, %")],
    }

    def __init__(self, parent, kind=None, params=None):
        super().__init__(parent)
        self.setWindowTitle("Действие сценария")
        self.form = QFormLayout(self)
        self.kind = QComboBox()
        for k, label in auto.ACTION_LABELS.items():
            self.kind.addItem(label, k)
        kind = kind or auto.ACTION_LABELS and next(iter(auto.ACTION_LABELS))
        if kind:
            idx = list(auto.ACTION_LABELS).index(kind)
            self.kind.setCurrentIndex(idx)
        self.edits: dict[str, QLineEdit] = {}
        self.form.addRow("Тип действия:", self.kind)
        self.kind.currentIndexChanged.connect(self._rebuild_fields)
        self._rebuild_fields(params or {})
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.form.addRow(bb)

    def _rebuild_fields(self, values=None) -> None:
        values = values or {}
        for e in self.edits.values():
            self.form.removeRow(e)
        self.edits.clear()
        kind = self.kind.currentData()
        for key, label in self.FIELDS.get(kind, []):
            e = QLineEdit(str(values[key]) if values.get(key) is not None else "")
            self.edits[key] = e
            self.form.addRow(label + ":", e)

    def result_values(self) -> tuple[str, dict]:
        kind = self.kind.currentData()
        params = {}
        for key, e in self.edits.items():
            text = e.text().strip()
            if text:
                params[key] = text
        return kind, params


class ProfileDialog(QDialog):
    def __init__(self, parent, prof=None, actions=None):
        super().__init__(parent)
        self.setWindowTitle("Сценарий автоматизации")
        form = QFormLayout(self)
        self.name = QLineEdit(prof["name"] if prof else "")
        self.desc = QLineEdit(prof["description"] if prof else "")
        self.trigger = QComboBox()
        for _k, label in TRIGGERS:
            self.trigger.addItem(label)
        self.value = QLineEdit(prof["trigger_value"] or "" if prof else "")
        self.enabled = QComboBox()
        self.enabled.addItem("Выключен")
        self.enabled.addItem("Включён")
        form.addRow("Название:", self.name)
        form.addRow("Описание:", self.desc)
        form.addRow("Триггер:", self.trigger)
        form.addRow("Параметр триггера:", self.value)
        form.addRow("Состояние:", self.enabled)
        self.table = make_table(["Действие", "Параметры"])
        self.table.setMinimumHeight(140)
        form.addRow("Шаги:", self.table)
        self._actions: list[tuple[str, dict]] = list(actions or [])
        self._render_actions()
        btns = button_row(("Добавить шаг", self._add_step), ("Изменить шаг", self._edit_step),
                          ("Удалить шаг", self._del_step), ("Вверх", lambda: self._move(-1)), ("Вниз", lambda: self._move(1)))
        w = QLabel()
        w.setLayout(btns)
        form.addRow(w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        if prof:
            idx = [k for k, _ in TRIGGERS].index(prof["trigger_kind"])
            self.trigger.setCurrentIndex(idx)
            self.enabled.setCurrentIndex(1 if prof["enabled"] else 0)

    def _render_actions(self) -> None:
        fill_table(self.table, [[auto.ACTION_LABELS.get(k, k), json.dumps(p, ensure_ascii=False)] for k, p in self._actions])

    def _add_step(self) -> None:
        dlg = ActionDialog(self)
        if dlg.exec():
            self._actions.append(dlg.result_values())
            self._render_actions()

    def _edit_step(self) -> None:
        r = self.table.currentRow()
        if r < 0 or r >= len(self._actions):
            return
        kind, params = self._actions[r]
        dlg = ActionDialog(self, kind=kind, params=params)
        if dlg.exec():
            self._actions[r] = dlg.result_values()
            self._render_actions()

    def _del_step(self) -> None:
        r = self.table.currentRow()
        if 0 <= r < len(self._actions):
            del self._actions[r]
            self._render_actions()

    def _move(self, delta: int) -> None:
        r = self.table.currentRow()
        n = r + delta
        if 0 <= r < len(self._actions) and 0 <= n < len(self._actions):
            self._actions[r], self._actions[n] = self._actions[n], self._actions[r]
            self.table.selectRow(n)
            self._render_actions()

    def result_values(self) -> dict:
        return {"name": self.name.text().strip(), "description": self.desc.text().strip(),
                "trigger_kind": [k for k, _ in TRIGGERS][self.trigger.currentIndex()],
                "trigger_value": self.value.text().strip() or None,
                "enabled": self.enabled.currentIndex() == 1}


class AutomationCenterPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Automation Center")
        self.ctx = ctx
        self.store = auto.AutomationStore(ctx.db)
        self.layout_.addLayout(button_row(
            ("Создать сценарий", self.add_profile), ("Изменить", self.edit_profile), ("Удалить", self.delete_profile),
            ("Запустить", self.run_now), ("История запусков", self.show_history)))
        self.table = make_table(["Название", "Описание", "Триггер", "Шагов", "Состояние"])
        self.layout_.addWidget(self.table, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.layout_.addWidget(self.status)
        self.reload()

    def reload(self) -> None:
        profiles = self.store.profiles()
        rows = [[p["name"], p["description"] or "—",
                 p["trigger_kind"] + (f" ({p['trigger_value']})" if p["trigger_value"] else ""),
                 p["steps"], "включён" if p["enabled"] else "выключен"] for p in profiles]
        fill_table(self.table, rows, user_data=[p["id"] for p in profiles])

    def _selected(self):
        pid = selected_data(self.table)
        if pid is None:
            info(self, "NEXUS DESK", "Выберите сценарий в таблице.")
        return pid

    def add_profile(self) -> None:
        dlg = ProfileDialog(self)
        if dlg.exec():
            v = dlg.result_values()
            if not v["name"]:
                error(self, "Нужно название сценария.")
                return
            try:
                pid = self.store.add_profile(v["name"], v["description"], v["trigger_kind"], v["trigger_value"], v["enabled"])
                self.store.set_actions(pid, dlg._actions)
            except (auto.AutomationError, ValueError) as e:
                error(self, str(e))
                return
            self.reload()

    def edit_profile(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        prof = self.store.profile(pid)
        dlg = ProfileDialog(self, prof, self.store.actions(pid))
        if dlg.exec():
            v = dlg.result_values()
            try:
                self.store.update_profile(pid, **v)
                self.store.set_actions(pid, dlg._actions)
            except (auto.AutomationError, ValueError) as e:
                error(self, str(e))
                return
            self.reload()

    def delete_profile(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        if not confirm(self, "Удаление сценария", "Удалить сценарий?"):
            return
        self.store.delete_profile(pid)
        try:
            self.ctx.scheduler.remove_job(f"automation:{pid}")
        except KeyError:
            pass
        self.reload()

    def run_now(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        prof = self.store.profile(pid)
        if not confirm(self, "Запуск сценария",
                       f"Запустить сценарий «{prof['name']}»? Действия — из белого списка; запуск программ журналируется."):
            self.status.setText(f"Сценарий «{prof['name']}» отменён")
            return
        self.status.setText("Выполнение сценария…")
        # submit(fn, on_result, on_error, *args): ctx и pid — аргументы run_profile (был баг: ctx/pid
        # попадали в on_result/on_error → TypeError "multiple values")
        self.ctx.workers.submit(auto.run_profile, self._run_done, self._run_fail, self.ctx, pid)

    def _run_done(self, res: dict) -> None:
        ok_n = sum(1 for r in res["results"] if r["ok"])
        lines = [f"{'OK' if r['ok'] else 'FAILED'} — {auto.ACTION_LABELS.get(r['kind'], r['kind'])}: {r['detail']}"
                 for r in res["results"]]
        self.status.setText(f"Сценарий «{res['name']}»: {ok_n}/{len(res['results'])} шагов выполнено")
        info(self, "NEXUS DESK", f"Сценарий «{res['name']}» завершён ({ok_n}/{len(res['results'])} шагов):\n"
             + "\n".join(lines))

    def _run_fail(self, msg: str) -> None:
        self.status.setText(f"Ошибка: {msg}")
        error(self, f"Сценарий не выполнен: {msg}")

    def show_history(self) -> None:
        rows = self.ctx.db.query("SELECT ts, action, result FROM activity_log WHERE source='automation_center' ORDER BY id DESC LIMIT 100")
        dlg = QDialog(self)
        dlg.setWindowTitle("История запусков сценариев")
        dl = QVBoxLayout(dlg)
        t = make_table(["Время", "Сценарий", "Результат"])
        fill_table(t, [[r["ts"], r["action"], r["result"]] for r in rows])
        t.resizeColumnsToContents()
        dl.addWidget(t)
        close = QPushButton("Закрыть")
        close.clicked.connect(dlg.accept)
        dl.addWidget(close)
        dlg.resize(700, 420)
        dlg.exec()

    def on_show(self) -> None:
        self.reload()
