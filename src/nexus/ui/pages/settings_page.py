from pathlib import Path

from nexus.adapters import windows as win
from nexus.adapters.platform_utils import IS_WIN
from nexus.core.module_registry import MODULES
from nexus.ui.components.common import confirm as ask, error as show_error
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from nexus.ui.pages.base import BasePage, card
from nexus.ui.theme_manager import THEMES


class SettingsPage(BasePage):
    def __init__(self, ctx, apply_theme, on_nav_order=None):
        super().__init__("Settings & Security")
        self.ctx, self.apply_theme, self.on_nav_order = ctx, apply_theme, on_nav_order
        cfg = ctx.config

        c = card()
        cl = QVBoxLayout(c)
        row = QHBoxLayout()
        row.addWidget(QLabel("Тема"))
        self.theme = QComboBox()
        self.theme.addItems(list(THEMES))
        self.theme.setCurrentText(cfg.get("theme"))
        row.addWidget(self.theme)
        row.addWidget(QLabel("Акцент"))
        self.accent = QComboBox()
        self.accents = {"Синий": "#4f8cff", "Зелёный": "#3ecf6e", "Оранжевый": "#ff9f43", "Фиолетовый": "#a37bff"}
        self.accent.addItems(list(self.accents))
        cur = next((k for k, v in self.accents.items() if v == cfg.get("accent")), "Синий")
        self.accent.setCurrentText(cur)
        row.addWidget(self.accent)
        row.addWidget(QLabel("Шрифт"))
        self.font = QSpinBox()
        self.font.setRange(8, 16)
        self.font.setValue(int(cfg.get("font_size")))
        row.addWidget(self.font)
        row.addWidget(QLabel("Плотность"))
        self.density = QComboBox()
        self.density.addItems(["comfortable", "compact"])
        self.density.setCurrentText(cfg.get("density"))
        row.addWidget(self.density)
        row.addStretch(1)
        cl.addLayout(row)
        for w in (self.theme, self.accent, self.density):
            w.currentTextChanged.connect(self._apply)
        self.font.valueChanged.connect(self._apply)
        self.layout_.addWidget(c)

        p = card()
        pl = QVBoxLayout(p)
        self.analytics = QCheckBox("Собирать локальную аналитику")
        self.analytics.setChecked(bool(cfg.get("analytics_enabled")))
        self.history = QCheckBox("Вести историю запусков")
        self.history.setChecked(bool(cfg.get("launch_history_enabled")))
        self.restore = QCheckBox("Открывать последнюю страницу при запуске")
        self.restore.setChecked(bool(cfg.get("restore_last_page")))
        for w in (self.analytics, self.history, self.restore):
            w.toggled.connect(self._save_flags)
            pl.addWidget(w)
        self.tray = QCheckBox("Сворачивать в трей при закрытии окна")
        self.tray.setChecked(bool(cfg.get("close_to_tray")))
        self.tray.toggled.connect(lambda v: cfg.set("close_to_tray", v))
        pl.addWidget(self.tray)
        self.autostart = QCheckBox("Запускать вместе с Windows" + ("" if IS_WIN else " (только Windows)"))
        self.autostart.setEnabled(IS_WIN)
        self.autostart.setChecked(win.autostart_enabled())
        self.autostart.clicked.connect(self._autostart)
        pl.addWidget(self.autostart)
        mrow = QHBoxLayout()
        self.interval = QSpinBox(); self.interval.setRange(250, 10000); self.interval.setSingleStep(250); self.interval.setSuffix(" мс")
        self.interval.setValue(int(cfg.get("monitor_interval_ms")))
        self.interval.valueChanged.connect(lambda v: cfg.set("monitor_interval_ms", v))
        self.days = QSpinBox(); self.days.setRange(1, 365); self.days.setSuffix(" дн.")
        self.days.setValue(int(cfg.get("history_days") or 30))
        self.days.valueChanged.connect(lambda v: cfg.set("history_days", v))
        self.limit = QSpinBox(); self.limit.setRange(10, 5000); self.limit.setSuffix(" МБ")
        self.limit.setValue(int(cfg.get("history_limit_mb")))
        self.limit.valueChanged.connect(lambda v: cfg.set("history_limit_mb", v))
        for t, w in (("Интервал опроса", self.interval), ("Хранить историю", self.days), ("Лимит истории", self.limit)):
            mrow.addWidget(QLabel(t)); mrow.addWidget(w)
        mrow.addStretch(1)
        pl.addLayout(mrow)
        pl.addWidget(QLabel(f"Данные: {ctx.data_dir}  (схема БД v{ctx.db.version()})"))
        brow = QHBoxLayout()
        b1 = QPushButton("Создать резервную копию БД")
        b1.clicked.connect(self.backup)
        b2 = QPushButton("Восстановить из копии…")
        b2.clicked.connect(self.restore_db)
        brow.addWidget(b1)
        brow.addWidget(b2)
        brow.addStretch(1)
        pl.addLayout(brow)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        pl.addWidget(self.status)
        self.layout_.addWidget(p)

        a = card()
        al = QVBoxLayout(a)
        al.addWidget(QLabel("Журнал действий"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        al.addWidget(self.log_view)
        self.layout_.addWidget(a, 1)

        o = card()
        ol = QVBoxLayout(o)
        ol.addWidget(QLabel("Порядок разделов навигации"))
        self.order_list = QListWidget()
        self.order_list.setMaximumHeight(160)
        ids = [m.id for m in MODULES]
        saved = cfg.get("nav_order") or []
        ordered = [i for i in saved if i in ids] + [i for i in ids if i not in saved]
        for mid in ordered:
            title = next(m.title for m in MODULES if m.id == mid)
            self.order_list.addItem(title)
            self.order_list.item(self.order_list.count() - 1).setData(0x0100, mid)  # Qt.UserRole
        orow = QHBoxLayout()
        b_up = QPushButton("↑")
        b_down = QPushButton("↓")
        b_save = QPushButton("Сохранить порядок")
        b_up.clicked.connect(lambda: self._move_order(-1))
        b_down.clicked.connect(lambda: self._move_order(1))
        b_save.clicked.connect(self._save_order)
        orow.addWidget(b_up)
        orow.addWidget(b_down)
        orow.addWidget(b_save)
        orow.addStretch(1)
        ol.addLayout(orow)
        self.layout_.addWidget(o)
        self.on_show()

    def _move_order(self, delta: int) -> None:
        r = self.order_list.currentRow()
        n = r + delta
        if 0 <= r < self.order_list.count() and 0 <= n < self.order_list.count():
            item = self.order_list.takeItem(r)
            self.order_list.insertItem(n, item)
            self.order_list.setCurrentRow(n)

    def _save_order(self) -> None:
        order = [self.order_list.item(i).data(0x0100) for i in range(self.order_list.count())]
        self.ctx.config.set("nav_order", order)
        if self.on_nav_order:
            self.on_nav_order(order)
        self.ctx.db.log_activity("nav_order", "ok", "settings")
        self.status.setText("Порядок разделов сохранён.")

    def _apply(self, *_):
        cfg = self.ctx.config
        cfg.set("theme", self.theme.currentText(), save=False)
        cfg.set("accent", self.accents[self.accent.currentText()], save=False)
        cfg.set("font_size", self.font.value(), save=False)
        cfg.set("density", self.density.currentText(), save=False)
        cfg.save()
        self.apply_theme()
        self.ctx.db.log_activity(f"theme={self.theme.currentText()}", "ok", "settings")

    def _save_flags(self, *_):
        cfg = self.ctx.config
        cfg.set("analytics_enabled", self.analytics.isChecked(), save=False)
        cfg.set("launch_history_enabled", self.history.isChecked(), save=False)
        cfg.set("restore_last_page", self.restore.isChecked(), save=False)
        cfg.save()

    def _autostart(self, checked):
        if not ask(self, "Автозапуск", ("Добавить" if checked else "Убрать") + " NEXUS DESK в автозапуск текущего пользователя (HKCU Run)?"):
            self.autostart.setChecked(not checked); return
        try:
            win.set_autostart(checked)
            self.ctx.db.log_activity(f"autostart={checked}", "ok", "settings")
        except Exception as e:
            self.autostart.setChecked(not checked); show_error(self, str(e))

    def backup(self):
        try:
            p = self.ctx.db.backup(self.ctx.data_dir / "backups")
            self.ctx.db.log_activity("backup", f"ok {p.name}", "settings")
            self.status.setText(f"Копия создана: {p}")
        except Exception as e:
            self.status.setText(f"Ошибка резервного копирования: {e}")
        self.on_show()

    def restore_db(self):
        f, _ = QFileDialog.getOpenFileName(self, "Резервная копия", str(self.ctx.data_dir / "backups"), "SQLite (*.db)")
        if not f:
            return
        if QMessageBox.question(self, "Восстановление", "Текущая БД будет заменена (копия сохранится как .before-restore). Продолжить?") != QMessageBox.Yes:
            return
        try:
            self.ctx.db.restore(Path(f))
            self.ctx.db.log_activity("restore", "ok", "settings")
            self.status.setText("База восстановлена.")
        except Exception as e:
            self.status.setText(f"Ошибка восстановления: {e}")
        self.on_show()

    def on_show(self):
        rows = self.ctx.db.query("SELECT ts,action,result,source FROM activity_log ORDER BY id DESC LIMIT 200")
        self.log_view.setPlainText("\n".join(f"{r['ts']}  [{r['source']}]  {r['action']} — {r['result']}" for r in rows))
