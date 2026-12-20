"""Release 2.0 Stage 15: global search service and custom navigation order."""
from types import SimpleNamespace

import pytest

from nexus.core.config import Config
from nexus.core.database import Database
from nexus.core.search import global_search
from nexus.modules.ai_center.store import AiStore
from nexus.modules.application_hub.store import AppStore
from nexus.modules.file_commander.service import Bookmarks
from nexus.modules.project_station.store import ProjectStore


@pytest.fixture
def ctx(tmp_path):
    db = Database(tmp_path / "n.db")
    cfg = Config(tmp_path / "c.json")
    c = SimpleNamespace(db=db, config=cfg, apps=AppStore(db, cfg), projects=ProjectStore(db, cfg),
                        ai=AiStore(db, cfg), bookmarks=Bookmarks(db))
    yield c
    db.close()


def seed(ctx, tmp_path):
    ctx.db.execute("INSERT INTO applications(name,source,identifier,discovered_at,path) "
                   "VALUES('Ollama','test','ollama-t','2026-01-01','C:/ollama')")
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "package.json").write_text("{}")
    ctx.projects.add_manual(str(proj))
    ctx.db.execute("INSERT INTO ai_tools(name,version,path,kind,source,status,detected_at) "
                   "VALUES('LM Studio','1','C:/lm','GUI','test','DETECTED','2026-01-01')")
    ctx.bookmarks.add(str(tmp_path / "docs"), title="Docs folder")


def test_global_search_finds_all_categories(ctx, tmp_path):
    seed(ctx, tmp_path)
    res = global_search(ctx, "ollama")
    assert any(r["category"] == "Программа" and r["action"][0] == "launch_app" for r in res)
    res = global_search(ctx, "proj")
    assert any(r["category"] == "Проект" and r["action"] == ("open_path", str(tmp_path / "proj")) for r in res)
    res = global_search(ctx, "lm")
    assert any(r["category"] == "AI-инструмент" for r in res)
    res = global_search(ctx, "docs")
    assert any(r["category"] == "Закладка" for r in res)
    res = global_search(ctx, "theme")
    assert any(r["category"] == "Настройка" and r["action"] == ("page", "settings") for r in res)
    res = global_search(ctx, "monitor")
    assert any(r["category"] == "Раздел" and r["action"] == ("page", "system_monitor") for r in res)
    assert global_search(ctx, "  ") == []


def test_global_search_limit_and_survives_broken_source(ctx, tmp_path):
    seed(ctx, tmp_path)
    del ctx.apps  # simulate a broken store; search must not raise
    res = global_search(ctx, "o", limit=5)
    assert len(res) <= 5


def test_nav_custom_order():
    from PySide6.QtWidgets import QApplication

    from nexus.ui.navigation import NavigationPanel

    QApplication.instance() or QApplication([])
    nav = NavigationPanel()
    nav.set_order(["settings", "system_monitor"])
    lay = nav.layout()
    order = sorted([mid for mid, b in nav.buttons.items() if lay.indexOf(b) >= 0],
                   key=lambda mid: lay.indexOf(nav.buttons[mid]))
    assert order[0] == "settings" and order[1] == "system_monitor"
    nav.set_order([])
    order2 = sorted([mid for mid, b in nav.buttons.items() if lay.indexOf(b) >= 0],
                    key=lambda mid: lay.indexOf(nav.buttons[mid]))
    assert order2 == order  # empty order keeps the current layout
