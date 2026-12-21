"""NEXUS CONTROL v1 — local Command Router with a strict allowlist (spec 3.0 §6.18; plan Task 6).
No LLM, no subprocess, no arbitrary text execution: every recognized phrase maps to a
predefined handler that returns an action tuple; anything else is honest UNKNOWN.
route() never launches anything itself — execution goes once through run_search_action."""
import logging
import re
from datetime import datetime

from nexus.core import module_registry as reg
from nexus.core.commands import log_command

log = logging.getLogger("nexus.control")

# «где <tool>» матчится только по известным инструментам разработки (review fix 4):
# произвольное «где бэкапы» не должно уверенно открывать Environment & Developer Center.
_DEV_TOOL_TOKENS = frozenset({
    "python", "pip", "git", "node", "npm", "java", "mvn", "gradle", "cargo", "rustc",
    "cmake", "ninja", "dotnet", "nvidia", "msvc", "окружение", "инструменты", "разработку",
})

# module id -> Russian words users say (reuses palette aliases plus extras)
MODULE_ALIASES: dict[str, str] = {
    "command_center": "главную главная главный home сводку",
    "system_monitor": "монитор мониторинг мониторинге систему загрузки",
    "application_hub": "программы приложения программ",
    "project_station": "проекты проект станцию проектов",
    "ai_center": "ии ai нейросети модели центр ии",
    "file_commander": "файлы файловый файлы папки",
    "windows_control": "windows виндоус управление системы управление",
    "digital_analytics": "аналитику аналитика статистику",
    "system_intelligence": "диагностику интеллект интеллекта проблемы",
    "hardware_center": "железо оборудование hardware плату",
    "backup_center": "бэкап бэкапы резервную копию backup копии",
    "automation_center": "автоматизацию автоматизации сценарии",
    "notifications": "уведомления оповещения колокольчик",
    "plugin_manager": "плагины плагин расширения",
    "settings": "настройки настройки параметры",
    "nexus_memory": "базу знаний база знаний память знания заметки",
    "storage_intelligence": "хранилище место диски большие файлы дубликаты дубля",
    "developer_center": "окружение инструменты разработку разработчик developer окружение python git node пути пути",
}

_METRIC_WORDS = {"cpu": "cpu", "процессор": "cpu", "про": "cpu", "ram": "ram", "память": "ram",
                 "оперативку": "ram", "gpu": "gpu", "видеокарту": "gpu", "видео": "gpu"}
_LABELS = {"cpu": "CPU", "ram": "RAM", "gpu": "GPU"}


class CommandRouter:
    def __init__(self, ctx, window):
        self.ctx, self.window = ctx, window

    # ---- public
    def route(self, text: str, confirm=None) -> dict:
        """Match `text` against the allowlist; return {status, text, action}."""
        try:
            result = self._match(self._normalize(text))
        except Exception as e:
            log.exception("router failed on %r", text)
            result = {"status": "FAILED", "text": f"Ошибка роутера: {e}", "action": None}
        log_command(self.ctx, "nexus_control", text, result["status"], result.get("text", "")[:200])
        return result

    # ---- internals
    def _normalize(self, text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").strip().lower()).replace("ё", "е")

    def _best_module(self, target: str):
        """Token-based matching (review fix 4): a module wins by the longest matched target
        token; aliases shorter than 4 chars match only by equality — so «ии» can no longer
        hijack «автоматизации», and «центр» loses «центр уведомлений» to notifications."""
        toks = target.split()
        best, best_score = None, 0
        for mod in reg.MODULES:
            aliases = set(MODULE_ALIASES.get(mod.id, "").split()) | {mod.title.lower()}
            for a in aliases:
                for t in toks:
                    if a == t:
                        s = len(t)
                    elif len(a) >= 4 and len(t) >= 4 and (t.startswith(a) or a.startswith(t)):
                        s = len(t)
                    else:
                        cp = 0
                        for ca, ct in zip(a, t):
                            if ca != ct:
                                break
                            cp += 1
                        s = len(t) if cp >= 6 and len(t) >= 6 else 0
                    if s > best_score:
                        best, best_score = mod, s
        return best

    def _match(self, q: str) -> dict:
        if not q:
            return {"status": "UNKNOWN", "text": "Пустая команда.", "action": None}

        # открой / покажи раздел
        m = re.match(r"^(?:откр(?:ой|ыть)|показ(?:ать|ывай)|переключись на)\s+(.+)$", q)
        if m:
            mod = self._best_module(m.group(1))
            if mod is not None:
                return {"status": "DONE", "text": f"Открываю: {mod.title}", "action": ("page", mod.id)}
            return {"status": "UNKNOWN", "text": f"Раздел «{m.group(1)}» не найден. Доступные разделы: открой + {', '.join(list(MODULE_ALIASES)[:5])}…", "action": None}

        # покажи загрузку <метрика>
        m = re.match(r"^покажи\s+(?:загрузку|статус|состояние)?\s*(.+)$", q)
        if m and any(w in m.group(1) for w in _METRIC_WORDS):
            word = next(w for w in _METRIC_WORDS if w in m.group(1))
            key = _METRIC_WORDS[word]
            latest = getattr(self.ctx.monitor, "latest", None) if self.ctx.monitor else None
            if not latest or latest.get(key) is None:
                return {"status": "UNAVAILABLE", "text": f"{_LABELS[key]}: данных пока нет — мониторинг ещё не собрал замер.", "action": None}
            return {"status": "DONE", "text": f"{_LABELS[key]}: {latest[key]:.0f}%", "action": None}

        # запусти <приложение>
        m = re.match(r"^(?:запусти|запустить|открой приложение)\s+(.+)$", q)
        if m:
            name = m.group(1)
            try:
                rows = self.ctx.apps.list(search=name)[:5]
            except Exception as e:
                return {"status": "FAILED", "text": f"Каталог программ недоступен: {e}", "action": None}
            exact = next((r for r in rows if name in (r["name"] or "").lower()), None)
            if exact:
                return {"status": "DONE", "text": f"Запускаю «{exact['name']}»", "action": ("launch_app", exact["id"])}
            return {"status": "UNKNOWN", "text": f"Программа «{name}» не найдена в каталоге.", "action": None}

        # найди большие файлы — хитрый алиас на Storage Intelligence
        if re.match(r"^(?:найди|покажи)\s+большие\s+файлы", q):
            return {"status": "DONE", "text": "Открываю Storage Intelligence — большие файлы.", "action": ("page", "storage_intelligence")}

        # проверь окружение / где <инструмент> — Environment & Developer Center
        if re.match(r"^(?:проверь|проверить)\s+(?:окружение|среду|инструменты)", q):
            return {"status": "DONE", "text": "Открываю Environment & Developer Center — инструменты.", "action": ("page", "developer_center")}
        m = re.match(r"^где\s+(\w+)", q)
        if m and m.group(1) in _DEV_TOOL_TOKENS:
            return {"status": "DONE", "text": f"Ищу «{m.group(1)}» в окружении разработки.", "action": ("page", "developer_center")}

        # Boot Analyzer / Network Intelligence / Resource Planner — хитрые алиасы на разделы
        if re.match(r"^(?:проанализируй|анализ)\s+(?:загрузку|запуск|boot|autostart|автозагрузк)", q):
            return {"status": "DONE", "text": "Открываю Windows Control → Boot Analyzer.", "action": ("page", "windows_control")}
        if re.match(r"^(?:сетевые\s+соединения|соединения|network|сеть)\b", q):
            return {"status": "DONE", "text": "Открываю System Monitor → Сеть.", "action": ("page", "system_monitor")}
        if re.match(r"^(?:ресурсы\s+модели|оценка\s+модели|планер\s+ресурсов|resource\s+planner)", q):
            return {"status": "DONE", "text": "Открываю AI Command Center → Resource Planner.", "action": ("page", "ai_center")}
        if re.match(r"^(?:зависимости|зависимости\s+проекта|что\s+нужно\s+для\s+проекта|dependency)", q):
            return {"status": "DONE", "text": "Открываю Environment & Developer Center → Зависимости.", "action": ("page", "developer_center")}

        # найди <q> — глобальный поиск
        m = re.match(r"^(?:найди|найти|поиск)\s+(.+)$", q)
        if m:
            return {"status": "DONE", "text": f"Ищу: {m.group(1)}", "action": ("search", m.group(1))}

        # что ты знаешь про <q> — поиск по базе знаний (спека §6.17)
        m = re.match(r"^(?:что ты знаешь про|что известно про|база знаний)\s+(.+)$", q)
        if m:
            from nexus.modules.nexus_memory.store import KnowledgeStore
            from nexus.modules.nexus_memory.indexer import FileIndexer
            needle = m.group(1).strip()
            try:
                hits = KnowledgeStore(self.ctx.db).items(search=needle, limit=10)
                files = FileIndexer(self.ctx.db).search_files(needle, limit=10)
            except Exception as e:
                return {"status": "FAILED", "text": f"База знаний недоступна: {e}", "action": None}
            if hits or files:
                return {"status": "DONE",
                        "text": f"По «{needle}»: в базе знаний {len(hits)} записей, в индексе файлов {len(files)}.",
                        "action": ("page", "nexus_memory")}
            return {"status": "DONE", "text": f"В базе знаний ничего не нашёл по «{needle}». Добавьте заметку в Nexus Memory.", "action": None}

        # ошибки за сегодня
        if "ошибк" in q or "ошибк" in q:
            try:
                today = datetime.now().strftime("%Y-%m-%d")
                rows = self.ctx.db.query("SELECT COUNT(*) AS n FROM activity_log WHERE ts LIKE ? AND (result LIKE 'fail%' OR result LIKE 'err%')", (today + "%",))
                n = rows[0]["n"]
            except Exception as e:
                return {"status": "FAILED", "text": f"Журнал недоступен: {e}", "action": None}
            return {"status": "DONE", "text": f"Ошибок за сегодня: {n}", "action": None}

        # ничего не подошло — честный отказ, ничего не выполняем
        return {"status": "UNKNOWN", "text": "Команда не распознана. NEXUS CONTROL работает только по разрешённому списку: «открой <раздел>», «покажи загрузку CPU/RAM/GPU», «запусти <программа>», «найди <запрос>», «ошибки за сегодня».", "action": None}
