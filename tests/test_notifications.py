import pytest
from nexus.core.config import Config
from nexus.core.database import Database
from nexus.modules.notifications.service import NotificationService


def svc(tmp_path):
    cfg = Config(tmp_path / "c.json")
    return NotificationService(Database(tmp_path / "n.db"), cfg), cfg


def test_dedupe_and_mute(tmp_path):
    s, cfg = svc(tmp_path)
    assert s.add("warning", "a", dedupe_key="k") and s.add("warning", "a", dedupe_key="k") is None
    cfg.set("notifications_muted", ["info"])
    assert s.add("info", "x") is None
    assert s.unread() == 1
    s.mark_all_read(); assert s.unread() == 0
    with pytest.raises(ValueError): s.add("bogus", "x")
