"""Entity Graph page (spec 3.0 §6 data links; plan increment 9 Task 2) — functional graph of
knowledge entities (apps/projects/models/notes/files): visual node-link diagram + connections
table + related lookup. Read-only derivation; on_show auto-syncs catalogs into the KB first."""
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (QComboBox, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from nexus.modules.entity_graph import service as eg
from nexus.modules.nexus_memory.store import KnowledgeStore
from nexus.modules.nexus_memory.sync import sync_references
from nexus.ui.components.common import fill_table, make_table
from nexus.ui.pages.base import BasePage

_KIND_LABELS = {"note": "Заметка", "app": "Программа", "project": "Проект", "ai_model": "AI-модель",
                "error": "Ошибка", "fix": "Исправление", "indexed_file": "Файл",
                "tool": "Инструмент", "process": "Процесс", "event": "Событие"}
# Цвета узлов по kind (знания — синий по умолчанию; runtime — distinct)
_KIND_COLORS = {"tool": QColor(62, 207, 110), "process": QColor(255, 159, 67), "event": QColor(163, 123, 255)}
_DEFAULT_NODE_COLOR = QColor(79, 140, 255)
# Стиль рёбер по relation: (цвет, толщина, стиль)
_RELATION_PEN = {
    "link": (QColor(79, 140, 255), 2, Qt.SolidLine),
    "requires": (QColor(62, 207, 110), 2, Qt.SolidLine),
    "runs": (QColor(255, 159, 67), 2, Qt.SolidLine),
    "tag": (QColor(130, 130, 130, 110), 1, Qt.DashLine),
    "in": (QColor(255, 159, 67, 150), 1, Qt.DashLine),
    "launch": (QColor(163, 123, 255, 150), 1, Qt.DashLine),
}
_RUNTIME_KINDS = ("tool", "process", "event")


class EntityGraphPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Entity Graph")
        self.ctx = ctx
        self.store = KnowledgeStore(ctx.db)
        self._graph = {"nodes": [], "edges": [],
                       "stats": {"nodes": 0, "edges": 0, "links": 0, "tag_edges": 0, "skipped_tag_groups": 0}}

        row = QHBoxLayout()
        row.addWidget(QPushButton("Обновить граф", clicked=self.refresh_graph))
        row.addWidget(QLabel("Показывать:"))
        self.relation_filter = QComboBox()
        self.relation_filter.addItem("все связи", "")
        self.relation_filter.addItem("только явные связи", "link")
        self.relation_filter.addItem("только общие теги", "tag")
        self.relation_filter.currentIndexChanged.connect(lambda *_: self._fill_connections())
        row.addWidget(self.relation_filter)
        row.addWidget(QLabel("Узлы:"))
        self.kind_filter = QComboBox()
        self.kind_filter.addItem("все сущности", "")
        self.kind_filter.addItem("знания", "knowledge")
        self.kind_filter.addItem("инструменты", "tool")
        self.kind_filter.addItem("процессы", "process")
        self.kind_filter.addItem("события", "event")
        self.kind_filter.currentIndexChanged.connect(lambda *_: self._draw_visual(self._graph))
        row.addWidget(self.kind_filter)
        row.addStretch(1)
        self.layout_.addLayout(row)

        # visual node-link graph
        self.scene = QGraphicsScene()
        self.view = QGraphicsView(self.scene)
        self.view.setMinimumHeight(240)
        self.layout_.addWidget(self.view, 2)

        # connections table
        self.conn_t = make_table(["Откуда", "Связь", "Куда"])
        self.conn_t.setMaximumHeight(160)
        self.layout_.addWidget(self.conn_t, 1)

        # related lookup
        rel_row = QHBoxLayout()
        rel_row.addWidget(QLabel("Связи сущности:"))
        self.related_combo = QComboBox()
        self.related_combo.currentIndexChanged.connect(lambda *_: self.show_related())
        rel_row.addWidget(self.related_combo, 1)
        self.layout_.addLayout(rel_row)
        self.related_l = QLabel("—")
        self.related_l.setObjectName("muted")
        self.related_l.setWordWrap(True)
        self.layout_.addWidget(self.related_l)

        self.status_l = QLabel("Граф не строился. Нажмите «Обновить граф».")
        self.status_l.setObjectName("muted")
        self.status_l.setWordWrap(True)
        self.layout_.addWidget(self.status_l)

    def on_show(self):
        self.refresh_graph()

    def refresh_graph(self):
        def work():
            # автосинк каталогов в базу знаний (идемпотентно), затем граф из реальных данных
            # (include_runtime: + инструменты/процессы/событы как узлы)
            sync_references(self.store, self.ctx.apps, self.ctx.projects, self.ctx.ai)
            return eg.build_graph(self.ctx, include_runtime=True)
        self.status_l.setText("Строю граф…")
        self.run_async(self.ctx, work, self._render, lambda e: self.status_l.setText(f"Граф: {e}"), key="graph")

    def _render(self, graph):
        self._graph = graph
        self._draw_visual(graph)
        self._fill_connections()
        self._fill_related_combo(graph)
        st = graph["stats"]
        if st["nodes"] == 0:
            self.status_l.setText("Граф пуст — добавьте сущности в Nexus Memory (заметки, теги, связи).")
            return
        bk = st.get("by_kind", {})
        knowledge = sum(v for k, v in bk.items() if k not in _RUNTIME_KINDS)
        text = (f"Узлов: {st['nodes']} (знаний: {knowledge} · инструментов: {bk.get('tool', 0)} · "
                f"процессов: {bk.get('process', 0)} · событий: {bk.get('event', 0)}) · Связей: {st['edges']}")
        rel = st.get("relations", {})
        rt = [f"{r}: {n}" for r, n in sorted(rel.items()) if r in ("requires", "runs", "in", "launch")]
        if rt:
            text += " (" + ", ".join(rt) + ")"
        if st["skipped_tag_groups"]:
            text += f" · пропущено больших групп тегов: {st['skipped_tag_groups']}"
        self.status_l.setText(text)

    def _visible_nodes(self, graph):
        """Узлы по фильтру kind (фильтр влияет только на визуал; таблица связей — по relation)."""
        kf = self.kind_filter.currentData()
        nodes = graph.get("nodes", [])
        if not kf:
            return nodes
        if kf == "knowledge":
            return [n for n in nodes if n["kind"] not in _RUNTIME_KINDS]
        return [n for n in nodes if n["kind"] == kf]

    def _draw_visual(self, graph):
        self.scene.clear()
        nodes = self._visible_nodes(graph)
        if not nodes:
            return
        radius = 60 + 14 * len(nodes)
        pos = {}
        for i, node in enumerate(nodes):
            ang = 2 * math.pi * i / len(nodes)
            x, y = radius * math.cos(ang), radius * math.sin(ang)
            pos[node["id"]] = (x, y)
            label = f"{_KIND_LABELS.get(node['kind'], node['kind'])}: {node['title'][:28]}"
            item = self.scene.addText(label)
            item.setPos(x, y)
            item.setZValue(1)
            item.setDefaultTextColor(_KIND_COLORS.get(node["kind"], _DEFAULT_NODE_COLOR))
        for e in graph["edges"]:
            if e["from"] in pos and e["to"] in pos:
                (x1, y1), (x2, y2) = pos[e["from"]], pos[e["to"]]
                line = self.scene.addLine(x1, y1, x2, y2)
                color, width, style = _RELATION_PEN.get(e["relation"], (QColor(130, 130, 130), 1, Qt.SolidLine))
                line.setPen(QPen(color, width, style))
                line.setZValue(0)          # рёбра под узлами
        # сцена охватывает все видимые узлы (иначе крупные графы уезжают за вьюпорт)
        if nodes:
            self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-50, -50, 50, 50))
            try:
                self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
            except Exception:
                pass

    def _fill_connections(self):
        titles = {n["id"]: n["title"] for n in self._graph.get("nodes", [])}
        rel = self.relation_filter.currentData()
        rows = []
        for e in self._graph.get("edges", []):
            if rel and e["relation"] != rel:
                continue
            detail = f" ({e['detail']})" if e.get("detail") else ""
            rows.append([titles.get(e["from"], f"#{e['from']}"), f"{e['relation']}{detail}",
                         titles.get(e["to"], f"#{e['to']}")])
        fill_table(self.conn_t, rows)

    def _fill_related_combo(self, graph):
        self.related_combo.blockSignals(True)
        self.related_combo.clear()
        for n in graph["nodes"]:
            self.related_combo.addItem(f"{_KIND_LABELS.get(n['kind'], n['kind'])}: {n['title']}", n["id"])
        self.related_combo.blockSignals(False)
        if graph["nodes"]:
            self.related_combo.setCurrentIndex(0)
            self.show_related()
        else:
            self.related_l.setText("—")

    def show_related(self):
        nid = self.related_combo.currentData()
        if nid is None:
            self.related_l.setText("—")
            return
        # используем кэшированный граф (без перестроения) — review cleanup #4
        titles = {n["id"]: n["title"] for n in self._graph.get("nodes", [])}
        out = []
        for e in self._graph.get("edges", []):
            if e["from"] == nid:
                out.append(f"{titles.get(e['to'], '')} [{e['relation']}]")
            elif e["to"] == nid:
                out.append(f"{titles.get(e['from'], '')} [{e['relation']}]")
        self.related_l.setText("; ".join(out) if out else "Нет связанных сущностей.")
