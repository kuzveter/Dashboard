from datetime import date, datetime, time as dtime, timedelta

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateEdit, QFileDialog, QLabel

from nexus.modules.digital_analytics import reports
from nexus.ui.components.chart import LineChart
from nexus.ui.components.common import button_row, confirm, error, fill_table, info, make_table, safe_call
from nexus.ui.pages.base import BasePage
from PySide6.QtWidgets import QHBoxLayout

REPORTS = {"ТОП-20 приложений": ("top_apps", reports.top_apps), "По категориям": ("category", reports.by_category), "Активность по часам": ("hour", reports.by_hour),
           "Активность по дням": ("day", reports.by_day), "История запусков": ("history", reports.history), "Нагрузка CPU": ("load", reports.load_dynamics)}
PERIODS = {"День": "day", "Неделя": "week", "Месяц": "month", "Квартал": "quarter", "Пользовательский": "custom"}


class AnalyticsPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Digital Analytics")
        self.ctx = ctx
        row = QHBoxLayout()
        self.rep = QComboBox(); self.rep.addItems(list(REPORTS)); self.per = QComboBox(); self.per.addItems(list(PERIODS))
        self.rep.currentIndexChanged.connect(self.load); self.per.currentIndexChanged.connect(self.load)
        row.addWidget(self.rep); row.addWidget(self.per)
        self.d_from = QDateEdit(); self.d_from.setCalendarPopup(True)
        self.d_to = QDateEdit(); self.d_to.setCalendarPopup(True)
        self.d_from.setDate(QDate.currentDate().addDays(-7)); self.d_to.setDate(QDate.currentDate())
        self.d_from.dateChanged.connect(self.load); self.d_to.dateChanged.connect(self.load)
        self.d_from.setVisible(False); self.d_to.setVisible(False)
        row.addWidget(QLabel("с")); row.addWidget(self.d_from)
        row.addWidget(QLabel("по")); row.addWidget(self.d_to)
        self.layout_.addLayout(row)
        self.table = make_table(["Ключ", "Значение"]); self.layout_.addWidget(self.table, 1)
        self.chart = LineChart(); self.chart.setMaximumHeight(180); self.layout_.addWidget(self.chart)
        self.src = QLabel(""); self.src.setWordWrap(True); self.src.setObjectName("muted"); self.layout_.addWidget(self.src)
        self.enabled = QCheckBox("Сбор аналитики включён (история метрик и запусков)"); self.enabled.setChecked(bool(ctx.config.get("analytics_enabled")))
        self.enabled.toggled.connect(lambda v: ctx.config.set("analytics_enabled", v)); self.layout_.addWidget(self.enabled)
        self.layout_.addLayout(button_row(("Экспорт CSV", lambda: self.export("csv")), ("Экспорт JSON", lambda: self.export("json")), ("Очистить историю…", self.clear)))
        self.load()

    def _rng(self):
        kind = PERIODS[self.per.currentText()]
        if kind == "custom":
            self.d_from.setVisible(True); self.d_to.setVisible(True)
            s = datetime.combine(date.fromisoformat(self.d_from.date().toString("yyyy-MM-dd")), dtime.min)
            e = datetime.combine(date.fromisoformat(self.d_to.date().toString("yyyy-MM-dd")), dtime.max)
            return reports.period_range("custom", s, e)
        self.d_from.setVisible(False); self.d_to.setVisible(False)
        return reports.period_range(kind)

    def load(self, *_):
        kind, fn = REPORTS[self.rep.currentText()]
        r = fn(self.ctx.db, self._rng())
        fill_table(self.table, [[str(a), str(b)] for a, b in r["rows"]])
        pts = [(i, float(b)) for i, (_, b) in enumerate(r["rows"]) if isinstance(b, (int, float))]
        self.chart.set_series({"": pts} if len(pts) > 1 else {})
        self.src.setText(f"Источник: {r['source']}\nДостоверность: {r['confidence']}" + (f"\n{r['note']}" if r["note"] else "") + ("" if r["rows"] else "\nДанных за период нет."))

    def export(self, fmt):
        kind, _ = REPORTS[self.rep.currentText()]
        f, _ = QFileDialog.getSaveFileName(self, "Экспорт", f"{kind}.{fmt}", f"*.{fmt}")
        if f: safe_call(self, reports.export, self.ctx.db, kind, f, fmt, self._rng(), ok_msg=f"Сохранено: {f}")

    def clear(self):
        if confirm(self, "Очистка", "Удалить всю историю запусков и метрик? Это необратимо (резервную копию можно сделать в Настройках)."):
            reports.clear_history(self.ctx.db); self.load()

    def on_show(self): self.load()
