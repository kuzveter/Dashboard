"""Release 2.0 fixes: widget dialog drag&drop reorder (NEX-5), custom analytics period UI (NEX-4)."""
import copy
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from nexus.core.config import Config
from nexus.core.database import Database
from nexus.ui.pages.analytics_page import AnalyticsPage
from nexus.ui.pages.command_center_page import WIDGETS, DEFAULT_LAYOUT, CustomizeDialog


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_widget_dialog_move_buttons(qapp):
    d = CustomizeDialog(None, copy.deepcopy(DEFAULT_LAYOUT), set(), {})
    first = d.layout_data[0]["id"]
    d.move(0, 1)  # first item down
    assert d.layout_data[1]["id"] == first and d.layout_data[0]["id"] != first
    d.move(1, -1)  # ...and back up
    assert d.layout_data[0]["id"] == first


def test_widget_dialog_dnd_reorder(qapp):
    d = CustomizeDialog(None, copy.deepcopy(DEFAULT_LAYOUT), set(), {})
    ids_before = [it["id"] for it in d.layout_data]
    d.order.clear()
    for wid in reversed(ids_before):  # simulate the user dragging items into reverse order
        d.order.addItem(WIDGETS[wid])
    d._reorder()
    assert [it["id"] for it in d.layout_data] == list(reversed(ids_before))
    assert [d.order.item(i).text() for i in range(d.order.count())] == [WIDGETS[i] for i in reversed(ids_before)]


def test_widget_dialog_reset(qapp):
    d = CustomizeDialog(None, copy.deepcopy(DEFAULT_LAYOUT), set(), {})
    d.move(0, 1)
    d.reset()
    assert [it["id"] for it in d.layout_data] == list(WIDGETS)


def test_analytics_custom_period_ui(qapp, tmp_path):
    db = Database(tmp_path / "n.db")
    ctx = SimpleNamespace(db=db, config=Config(tmp_path / "c.json"))
    page = AnalyticsPage(ctx)
    assert page.d_from.isHidden() and page.d_to.isHidden()  # hidden for preset periods
    page.per.setCurrentText("Пользовательский")
    assert not page.d_from.isHidden() and not page.d_to.isHidden()
    s, e = page._rng()
    assert s < e and s.endswith("00:00") and e.endswith("59")
    page.per.setCurrentText("День")
    assert page.d_from.isHidden()
    db.close()
