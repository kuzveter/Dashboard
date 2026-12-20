"""DB migration 4 (command_history) + CommandRegistry (plan Task 4)."""
from nexus.core.application import AppContext
from nexus.core.commands import build_default_registry, log_command

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path)


def test_migration_4_creates_command_history(mini_ctx):
    assert mini_ctx.db.version() >= 4      # schema 4 = command_history; schema 5+ = NEXUS MEMORY
    assert mini_ctx.db.query("SELECT name FROM sqlite_master WHERE type='table' AND name='command_history'")
    mini_ctx.db.execute(
        "INSERT INTO command_history(ts, source, command, status) VALUES (?, ?, ?, ?)",
        ("2026-12-20T10:00:00", "palette", "open:system_monitor", "DONE"))
    rows = mini_ctx.db.query("SELECT command, status FROM command_history")
    assert rows[0]["command"] == "open:system_monitor" and rows[0]["status"] == "DONE"


def test_default_registry_lists_all_pages(mini_ctx):
    r = build_default_registry(mini_ctx, None)
    ids = [c.id for c in r.all()]
    assert "open:system_monitor" in ids and "open:command_center" in ids
    assert len(ids) >= 14                       # 15 разделов реестра + спец-команды
    assert r.get("open:system_monitor").category == "Разделы"


def test_registry_run_returns_action(mini_ctx):
    r = build_default_registry(mini_ctx, None)
    assert r.get("open:system_monitor").handler(mini_ctx, None) == ("page", "system_monitor")
    assert r.get("theme_toggle").handler(mini_ctx, None) == ("theme_toggle", "")


def test_log_command_writes_history(mini_ctx):
    log_command(mini_ctx, "palette", "open:notifications", "DONE")
    row = mini_ctx.db.query("SELECT source, status FROM command_history")
    assert row and row[0]["source"] == "palette" and row[0]["status"] == "DONE"
