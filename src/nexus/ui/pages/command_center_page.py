import copy
from datetime import datetime

from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
                               QListWidget, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from nexus.adapters import windows as win
from nexus.adapters import platform_utils as pu
from nexus.ui.components.common import fmt_bytes, fmt_pct
from nexus.ui.pages.base import BasePage, card

WIDGETS = {"clock": "Дата и время", "cpu": "CPU", "ram": "RAM", "gpu": "GPU", "disks": "Диски", "network": "Сеть", "processes": "Активные процессы",
           "recent_apps": "Последние приложения", "recent_projects": "Последние проекты", "events": "Последние события", "windows": "Компоненты Windows"}
DEFAULT_LAYOUT = [{"id": k, "visible": True, "span": 1} for k in WIDGETS]


def rows_for(wid: str, ctx, s: dict | None) -> list[tuple[str, str, str]]:
    """(key, label, value) — values come only from real readings; missing -> UNKNOWN/—."""
    if wid == "clock":
        n = datetime.now(); return [("date", "Дата", n.strftime("%d.%m.%Y")), ("time", "Время", n.strftime("%H:%M:%S"))]
    if wid in ("cpu", "ram", "gpu", "disks", "network", "processes") and not s:
        return [("wait", "Статус", "ожидание первого замера…")]
    if wid == "cpu":
        f = s["freq"]
        return [("load", "Загрузка", fmt_pct(s["cpu"])), ("freq", "Частота", f"{f['current']:.0f} МГц" if f else "UNKNOWN"), ("cores", "Ядер (лог.)", str(len(s["cores"])))]
    if wid == "ram":
        m = s["mem"]; return [("used", "Использовано", f"{fmt_bytes(m['used'])} ({m['percent']:.0f}%)"), ("avail", "Доступно", fmt_bytes(m["available"])), ("swap", "Swap", f"{m['swap_percent']:.0f}%")]
    if wid == "gpu":
        g = ctx.monitor.latest_gpu
        if not g["available"]: return [("none", "GPU", g["reason"])]
        x = g["gpus"][0]
        return [("name", "Модель", x["name"]), ("util", "Загрузка", fmt_pct(x["util"])), ("vram", "VRAM", f"{x['mem_used_mb']:.0f}/{x['mem_total_mb']:.0f} МБ"), ("temp", "Температура", f"{x['temp_c']:.0f} °C" if x["temp_c"] is not None else "UNKNOWN")]
    if wid == "disks":
        return [(d["mount"], d["mount"], f"{fmt_pct(d['percent'])}, свободно {fmt_bytes(d['free'])}" if d["percent"] is not None else d["status"]) for d in (s.get("disks") or [])] or [("none", "Диски", "нет данных")]
    if wid == "network":
        n = s["net"]; return [("down", "Входящий", f"{fmt_bytes(n['down'])}/с"), ("up", "Исходящий", f"{fmt_bytes(n['up'])}/с"), ("total", "Всего принято", fmt_bytes(n["total_recv"]))]
    if wid == "processes":
        top = sorted(ctx.monitor.latest_procs, key=lambda r: r["cpu"], reverse=True)[:5]
        return [(str(r["pid"]), r["name"], f"{r['cpu']:.1f}% · {fmt_bytes(r['rss'])}") for r in top] or [("none", "Процессы", "ожидание…")]
    if wid == "recent_apps":
        return [(r["name"], r["name"], r["t"]) for r in ctx.apps.recent()] or [("none", "Запусков ещё нет", "—")]
    if wid == "recent_projects":
        return [(r["path"], r["name"], r["last_modified"] or "—") for r in ctx.projects.recent()] or [("none", "Проектов нет", "просканируйте в Project Station")]
    if wid == "events":
        rows = ctx.db.query("SELECT ts,action,result FROM activity_log ORDER BY id DESC LIMIT 5")
        return [(str(i), r["ts"][11:], f"{r['action']} — {r['result']}") for i, r in enumerate(rows)]
    if wid == "windows":
        try:
            return [(c["name"], c["name"], c["status"]) for c in win.windows_components()]
        except pu.Unavailable as e:
            return [("na", "Windows", str(e))]
    return []


class CustomizeDialog(QDialog):
    def __init__(self, parent, layout, hidden_rows, all_rows):
        super().__init__(parent)
        self.setWindowTitle("Настройка виджетов")
        self.layout_data = copy.deepcopy(layout); self.hidden = set(hidden_rows); self.all_rows = all_rows
        self.v = QVBoxLayout(self); self.build()

    def build(self):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w: w.deleteLater()
        hint = QLabel("Порядок виджетов: перетащите мышью (или кнопками ↓↑)")
        self.v.addWidget(hint)
        self.order = QListWidget()
        self.order.setDragDropMode(QAbstractItemView.InternalMove)
        for it in self.layout_data:
            self.order.addItem(WIDGETS[it["id"]])
        self.order.model().rowsMoved.connect(self._reorder)
        self.v.addWidget(self.order)
        btns = QHBoxLayout()
        up, dn = QPushButton("↓ выше"), QPushButton("↑ ниже")
        up.clicked.connect(lambda: self.move(self.order.currentRow(), -1))
        dn.clicked.connect(lambda: self.move(self.order.currentRow(), 1))
        btns.addWidget(up); btns.addWidget(dn); btns.addStretch(1)
        bw = QWidget(); bw.setLayout(btns); self.v.addWidget(bw)
        host = QWidget(); g = QGridLayout(host)
        for i, it in enumerate(self.layout_data):
            cb = QCheckBox(WIDGETS[it["id"]]); cb.setChecked(it["visible"]); cb.toggled.connect(lambda v, it=it: it.update(visible=v)); g.addWidget(cb, i, 0)
            sp = QComboBox(); sp.addItems(["1 колонка", "2 колонки"]); sp.setCurrentIndex(it["span"] - 1); sp.currentIndexChanged.connect(lambda ix, it=it: it.update(span=ix + 1)); g.addWidget(sp, i, 1)
            col = 2
            for key, label, _v in self.all_rows.get(it["id"], []):
                if key in ("wait", "none", "na"): continue
                rb = QCheckBox(label[:18]); rb.setChecked(f"{it['id']}.{key}" not in self.hidden)
                rb.toggled.connect(lambda v, k=f"{it['id']}.{key}": self.hidden.discard(k) if v else self.hidden.add(k)); g.addWidget(rb, i, col); col += 1
        self.v.addWidget(host)
        reset = QPushButton("Восстановить стандартную компоновку"); reset.clicked.connect(self.reset); self.v.addWidget(reset)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); self.v.addWidget(bb)

    def _reorder(self, *args):
        """Drag&drop in the order list (NEX-5): sync layout_data to the new visual order."""
        inv = {WIDGETS[it["id"]]: it for it in self.layout_data}
        titles = [self.order.item(i).text() for i in range(self.order.count())]
        if len(titles) == len(self.layout_data) and all(t in inv for t in titles):
            self.layout_data = [inv[t] for t in titles]
        self.build()

    def move(self, i, d):
        j = i + d
        if 0 <= j < len(self.layout_data):
            self.layout_data[i], self.layout_data[j] = self.layout_data[j], self.layout_data[i]; self.build()

    def reset(self):
        self.layout_data = copy.deepcopy(DEFAULT_LAYOUT); self.hidden = set(); self.build()


class CommandCenterPage(BasePage):
    def __init__(self, ctx, navigate):
        super().__init__("Command Center")
        self.ctx, self.navigate = ctx, navigate
        qa = QHBoxLayout()
        for text, fn in (("Диспетчер задач NEXUS", lambda: navigate("system_monitor")), ("Файловый центр", lambda: navigate("file_commander")), ("AI Center", lambda: navigate("ai_center")),
                         ("Проекты", lambda: navigate("project_station")), ("Настройки Windows", self.win_settings), ("Запустить приложение…", lambda: navigate("application_hub")),
                         ("Настроить виджеты", self.customize)):
            b = QPushButton(text); b.clicked.connect(lambda _=False, f=fn: f()); qa.addWidget(b)
        qa.addStretch(1)
        self.layout_.addLayout(qa)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.layout_.addWidget(self.scroll, 1)
        self.host = QWidget(); self.grid = QGridLayout(self.host); self.scroll.setWidget(self.host)
        self.labels: dict[str, QLabel] = {}
        self.rebuild()
        ctx.monitor.sample_ready.connect(self.update_values)

    def layout_cfg(self):
        cfg = self.ctx.config.get("cc_layout")
        ids = {x["id"] for x in cfg or []}
        if not cfg or ids != set(WIDGETS):
            return copy.deepcopy(DEFAULT_LAYOUT)
        return cfg

    def rebuild(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w: w.deleteLater()
        self.labels.clear()
        r = c = 0
        for it in self.layout_cfg():
            if not it["visible"]: continue
            if it["span"] == 2 and c == 1: r, c = r + 1, 0
            f = card(); fl = QVBoxLayout(f)
            t = QLabel(WIDGETS[it["id"]]); t.setObjectName("h1"); t.setStyleSheet("font-size: 11pt;"); fl.addWidget(t)
            body = QLabel(); body.setWordWrap(True); fl.addWidget(body)
            self.labels[it["id"]] = body
            self.grid.addWidget(f, r, c, 1, it["span"])
            c += it["span"]
            if c >= 2: r, c = r + 1, 0
        self.update_values(self.ctx.monitor.latest)

    def update_values(self, s):
        if not self.isVisible() and s is not None: return
        hidden = set(self.ctx.config.get("cc_hidden_rows") or [])
        for wid, lab in self.labels.items():
            try:
                rows = [r for r in rows_for(wid, self.ctx, s) if f"{wid}.{r[0]}" not in hidden]
                lab.setText("\n".join(f"{l}: {v}" for _, l, v in rows) or "—")
            except Exception as e:
                lab.setText(f"Ошибка виджета: {e}"); self.ctx.bus.publish("app_error", f"widget {wid}: {e}")

    def customize(self):
        s = self.ctx.monitor.latest
        all_rows = {k: rows_for(k, self.ctx, s) for k in WIDGETS}
        d = CustomizeDialog(self, self.layout_cfg(), self.ctx.config.get("cc_hidden_rows") or [], all_rows)
        if d.exec():
            self.ctx.config.set("cc_layout", d.layout_data, save=False); self.ctx.config.set("cc_hidden_rows", sorted(d.hidden)); self.rebuild()

    def win_settings(self):
        try:
            if not pu.IS_WIN: raise pu.Unavailable("доступно только в Windows")
            import os; os.startfile("ms-settings:")
        except Exception as e:
            from nexus.ui.components.common import error; error(self, str(e))

    def on_show(self): self.update_values(self.ctx.monitor.latest)
