"""CommandRegistry — commands for the Command Palette (spec 3.0 §6.8; plan Task 4).
Handlers return the same action tuples global search uses, so MainWindow.run_search_action
is the single execution point. No side effects in handlers themselves."""
import logging
from dataclasses import dataclass
from typing import Callable

from nexus.core.module_registry import MODULES

log = logging.getLogger("nexus.commands")


@dataclass
class Command:
    id: str
    title: str
    category: str
    handler: Callable  # (ctx, window) -> action tuple ("page"|"launch_app"|"open_path"|"theme_toggle", value)
    keywords: str = ""  # search aliases (russian words users type)


# Russian search aliases for module commands (palette is a russian-UI product)
MODULE_KEYWORDS: dict[str, str] = {
    "command_center": "главная сводка командный центр home",
    "system_monitor": "монитор мониторинг система загрузка процесс температура",
    "application_hub": "программы приложения каталог запуск программы установленные",
    "project_station": "проекты проект станция git",
    "ai_center": "ии нейросети модели llm оллама",
    "file_commander": "файлы файлы папки проводник поиск",
    "windows_control": "windows управление автозагрузка службы питание звук",
    "digital_analytics": "аналитика статистика запуски отчеты",
    "system_intelligence": "диагностика интеллект проблемы рекомендации",
    "hardware_center": "оборудование железо процессор видеокарта память диски",
    "backup_center": "бэкап резервная копия backup восстановление",
    "automation_center": "автоматизация сценарии автоматизации",
    "notifications": "уведомления оповещения колокольчик",
    "plugin_manager": "плагины расширения модули",
    "nexus_memory": "база знаний память заметки знания связи индекс файлов",
    "entity_graph": "граф сущности связи данных graph connections узла рёбра граф",
    "storage_intelligence": "хранилище место диски большие файлы дубликаты занятое",
    "developer_center": "окружение инструменты разработку разработчик developer python git node пути зависимости",
    "settings": "настройки параметры тема приватность",
}


class CommandRegistry:
    def __init__(self):
        self._commands: dict[str, Command] = {}

    def register(self, command_id: str, title: str, category: str, handler: Callable, keywords: str = "") -> None:
        if command_id in self._commands:
            log.warning("command id %s already registered; overwriting", command_id)
        self._commands[command_id] = Command(command_id, title, category, handler, keywords=keywords)

    def all(self) -> list[Command]:
        return list(self._commands.values())

    def get(self, command_id: str) -> Command | None:
        return self._commands.get(command_id)


def _theme_toggle_handler(ctx, window) -> tuple:
    next_theme = "light" if (ctx.config.get("theme") or "dark") == "dark" else "dark"
    ctx.config.set("theme", next_theme)
    if window is not None:
        window.apply_theme()
    return ("theme_toggle", "")


def build_default_registry(ctx, window) -> CommandRegistry:
    r = CommandRegistry()
    for m in MODULES:
        r.register(f"open:{m.id}", f"Открыть: {m.title}", "Разделы",
                   lambda ctx_, window_, module_id=m.id: ("page", module_id),
                   keywords=MODULE_KEYWORDS.get(m.id, ""))
    r.register("theme_toggle", "Переключить тему (dark/light)", "Система", _theme_toggle_handler)
    r.register("show_notifications", "Открыть Центр уведомлений", "Система",
               lambda ctx, window: ("page", "notifications"))
    return r


def log_command(ctx, source: str, command: str, status: str, detail: str = "") -> None:
    """Every palette/router execution is recorded in command_history (honest journal)."""
    try:
        from datetime import datetime
        ctx.db.execute(
            "INSERT INTO command_history(ts, source, command, status, detail) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), source, command, status, detail))
    except Exception:
        log.exception("failed to record command history")


# ---- extended registry: persistent favorites + history (spec §6.8; plan increment 7 Task 3)
def get_favorites(ctx) -> list:
    """Favorite command ids (persisted in settings, no migration). Defensive: a hand-edited
    non-list config value yields [] rather than a list of characters."""
    raw = ctx.config.get("fav_commands")
    if not isinstance(raw, list):
        return []
    return [x for x in raw if isinstance(x, str)]


def is_favorite(ctx, command_id: str) -> bool:
    return command_id in get_favorites(ctx)


def toggle_favorite(ctx, command_id: str) -> bool:
    """Add/remove a command id from favorites; returns whether it is now favorite. No duplicates."""
    favs = get_favorites(ctx)
    if command_id in favs:
        favs.remove(command_id)
        now = False
    else:
        favs.append(command_id)
        now = True
    ctx.config.set("fav_commands", favs)
    return now


def recent_commands(ctx, limit: int = 10) -> list:
    """Most recent command_history entries (newest first), read-only view source."""
    try:
        rows = ctx.db.query("SELECT ts, source, command, status FROM command_history ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]
    except Exception:
        log.exception("failed to read command history")
        return []
