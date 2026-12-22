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

# NEXUS CONTROL v2: рус/англ имена инструментов → tool id (для запроса версий, spec §6.18)
TOOL_NAME_ALIASES = {
    "python": "python", "пайтон": "python", "питон": "python",
    "pip": "pip", "пип": "pip",
    "git": "git", "гит": "git",
    "node": "node", "нод": "node", "node.js": "node", "ноджс": "node",
    "npm": "npm", "нпм": "npm",
    "java": "java", "джава": "java", "jdk": "java",
    "maven": "maven", "mvn": "maven", "мейвен": "maven",
    "gradle": "gradle", "граدل": "gradle",
    "cargo": "cargo", "каго": "cargo",
    "rustc": "rustc", "rust": "rustc", "раст": "rustc", "golang": "go", "гоу": "go",
    "go": "go", "го": "go",
    "cmake": "cmake", "смейк": "cmake", "цмейк": "cmake",
    "ninja": "ninja", "нина": "ninja",
    "dotnet": "dotnet", ".net": "dotnet",
    "php": "php", "пхп": "php",
    "docker": "docker", "докер": "docker",
    "nvidia": "nvidia_smi", "cuda": "nvidia_smi", "нвидиа": "nvidia_smi",
    "msvc": "msvc",
}


def _default_detector():
    from nexus.adapters.development import detect_all
    return detect_all()

# module id -> Russian words users say (reuses palette aliases plus extras)
MODULE_ALIASES: dict[str, str] = {
    "command_center": "главную главная главный home сводку",
    "system_monitor": "монитор мониторинг мониторинге систему загрузки сеть сетевые",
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
    "developer_center": "окружение инструменты разработку разработчик developer окружение python git node пути пути зависимости",
    "entity_graph": "граф сущности связи данных graph connections узла рёбра граф",
}

_METRIC_WORDS = {"cpu": "cpu", "процессор": "cpu", "про": "cpu", "ram": "ram", "память": "ram",
                 "оперативку": "ram", "gpu": "gpu", "видеокарту": "gpu", "видео": "gpu"}
_LABELS = {"cpu": "CPU", "ram": "RAM", "gpu": "GPU"}


class CommandRouter:
    def __init__(self, ctx, window, detector=None):
        self.ctx, self.window = ctx, window
        self.detector = detector          # injectable for tests; default = development.detect_all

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

    def _version_report(self, tools_str: str) -> dict:
        """Honest version report from the tool detector; never invents a version."""
        detector = self.detector or _default_detector
        try:
            tools = detector()
        except Exception as e:
            return {"status": "FAILED", "text": f"Детекция инструментов не удалась: {e}", "action": None}
        by_id = {t.get("id"): t for t in tools}
        if tools_str:
            ids = []
            for tok in re.split(r"[,;]| и |\s+", tools_str):
                tok = tok.strip()
                if tok and tok in TOOL_NAME_ALIASES:
                    tid = TOOL_NAME_ALIASES[tok]
                    if tid not in ids:
                        ids.append(tid)
            if not ids:
                return {"status": "UNKNOWN", "text": f"Не понял, какие версии проверить («{tools_str}»).", "action": None}
            parts = []
            for tid in ids:
                t = by_id.get(tid)
                title = (t or {}).get("title", tid)
                if t is None:
                    parts.append(f"{title}: UNKNOWN")
                elif t.get("found"):
                    parts.append(f"{title}: {t.get('version') or 'UNKNOWN'}")
                else:
                    parts.append(f"{title}: UNAVAILABLE")
            return {"status": "DONE", "text": "Версии: " + " · ".join(parts), "action": None}
        found = [t for t in tools if t.get("found")]
        parts = [f"{t.get('title', t.get('id'))}: {t.get('version') or 'UNKNOWN'}" for t in found]
        n_un = sum(1 for t in tools if not t.get("found"))
        text = "Версии: " + ("; ".join(parts) if parts else "инструменты не найдены")
        if n_un:
            text += f" · недоступно: {n_un}"
        return {"status": "DONE", "text": text, "action": None}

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
                        if t.startswith(a) and len(t) > len(a):
                            # алива — префикс более длинного токена: отказ, если остаток кирилличный
                            # («граф» не должен хватать «график»); цифровые суффиксы («python3») ок
                            rest = t[len(a):]
                            s = 0 if any("\u0400" <= ch <= "\u04FF" for ch in rest) else len(t)
                        else:
                            s = len(t)   # частичный ввод аливы («сущн» → «сущности»)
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

    def _plugin_command_action(self, q: str):
        """Match q against active plugin command titles (normalized, review fix 9); return
        ("plugin_command", "pid:cid") or None. Used as a fallback at built-in UNKNOWN exits too."""
        try:
            plug_cmds = self.ctx.plugins.active_commands()
        except Exception:
            return None
        for c in plug_cmds:
            t = self._normalize(c["title"] or "")
            if t and (t == q or (len(t) >= 3 and t in q)):
                return ("plugin_command", f"{c['plugin_id']}:{c['command_id']}")
        return None

    def _match(self, q: str) -> dict:
        if not q:
            return {"status": "UNKNOWN", "text": "Пустая команда.", "action": None}

        # открой / покажи раздел
        m = re.match(r"^(?:откр(?:ой|ыть)|показ(?:ать|ывай)|переключись на)\s+(.+)$", q)
        if m:
            mod = self._best_module(m.group(1))
            if mod is not None:
                return {"status": "DONE", "text": f"Открываю: {mod.title}", "action": ("page", mod.id)}
            pa = self._plugin_command_action(q)
            if pa:
                return {"status": "DONE", "text": "Выполняю команду плагина", "action": pa}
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

        # NEXUS CONTROL v2: версия инструмента (spec §6.18 «Проверь установленные версии Python»)
        m = re.match(r"^(?:какая\s+)?верси[яи]\s+(.+)$", q)
        if not m:
            m = re.match(r"^провер[ьи](?:те)?\s+версии(?:\s+(.+))?$", q)
        if m:
            tools_str = (m.group(1) or "").strip() if m.lastindex else ""
            return self._version_report(tools_str)

        # NEXUS CONTROL v2: запуск рабочего окружения (автоматизации) — ДО ветки «запусти <программа>»
        m = re.match(r"^(?:запусти|запустить)\s+(?:рабочее\s+|рабочую\s+)?окружение\s+(.+)$", q)
        if m:
            name = m.group(1).strip()
            try:
                from nexus.modules.automation_center.service import AutomationStore
                profiles = AutomationStore(self.ctx.db).profiles()
            except Exception as e:
                return {"status": "FAILED", "text": f"Каталог автоматизаций недоступен: {e}", "action": None}
            prof = next((p for p in profiles if (p["name"] or "").lower() == name), None)
            if prof is None:
                prof = next((p for p in profiles if name in (p["name"] or "").lower()), None)
            if prof:
                return {"status": "DONE", "text": f"Запускаю окружение «{prof['name']}»", "action": ("run_automation", prof["id"])}
            pa = self._plugin_command_action(q)
            if pa:
                return {"status": "DONE", "text": "Выполняю команду плагина", "action": pa}
            return {"status": "UNKNOWN", "text": f"Окружение «{name}» не найдено в Automation Center.", "action": None}
        # «запусти окружение» без имени — честный UNKNOWN, не «программа не найдена»
        if re.match(r"^(?:запусти|запустить)\s+(?:рабочее\s+|рабочую\s+)?окружение$", q):
            return {"status": "UNKNOWN", "text": "Укажите название окружения, например: запусти окружение Dev Setup.", "action": None}

        # запусти <приложение>  («открой приложение …» убрано: фразу ловит ранняя ветка «открой <раздел>»,
        # альтернатива здесь была мёртвой — cleanup)
        m = re.match(r"^(?:запусти|запустить)\s+(.+)$", q)
        if m:
            name = m.group(1)
            try:
                rows = self.ctx.apps.list(search=name)[:5]
            except Exception as e:
                return {"status": "FAILED", "text": f"Каталог программ недоступен: {e}", "action": None}
            exact = next((r for r in rows if name in (r["name"] or "").lower()), None)
            # fallback на лучший fuzzy-кандидат: точное вхождение подстроки слишком строгое
            # («запусти калькулятор виндовс» → «Калькулятор») — cleanup
            target = exact or (rows[0] if rows else None)
            if target:
                return {"status": "DONE", "text": f"Запускаю «{target['name']}»", "action": ("launch_app", target["id"])}
            pa = self._plugin_command_action(q)
            if pa:
                return {"status": "DONE", "text": "Выполняю команду плагина", "action": pa}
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
        if re.match(r"^(?:зависимости|что\s+нужно\s+для\s+проекта|dependency)", q):
            return {"status": "DONE", "text": "Открываю Environment & Developer Center → Зависимости.", "action": ("page", "developer_center")}
        if re.match(r"^(?:граф(?:\s|$)|связи\s+данных|entity\s*graph)", q):
            return {"status": "DONE", "text": "Открываю Entity Graph — граф сущностей.", "action": ("page", "entity_graph")}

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

        # расширенные плагины: команды АКТИВНЫХ плагинов (spec §19) — fallback после встроенных команд
        pa = self._plugin_command_action(q)
        if pa:
            return {"status": "DONE", "text": "Выполняю команду плагина", "action": pa}

        # ничего не подошло — честный отказ, ничего не выполняем
        return {"status": "UNKNOWN", "text": "Команда не распознана. NEXUS CONTROL работает только по разрешённому списку: «открой <раздел>», «покажи загрузку CPU/RAM/GPU», «запусти <программа>», «найди <запрос>», «ошибки за сегодня» + команды активных плагинов.", "action": None}
