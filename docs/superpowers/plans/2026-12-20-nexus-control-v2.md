# NEXUS CONTROL v2 + Extended Command Registry Implementation Plan (Release 3.0 increment 7, spec §6.18 + §6.8)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** NEXUS CONTROL v2 — роутер с запросом версий инструментов и запуском рабочего окружения (автоматизации) с подтверждением; расширенный реестр команд — избранное (персистентное) и история команд в палитре. Всё по allowlist, без subprocess на произвольный текст, с журналом и подтверждениями опасных действий.

**Architecture:** `core/control.py` (v2-ветки: версии + окружение, инъекция detector для тестов), `ui/main_window.py` (ветка run_automation: confirm + workers.submit(run_profile)), `core/commands.py` (favorites/recent helpers), `ui/components/command_palette.py` (★ избранное сверху + история). Без миграций БД (избранное в settings, история в command_history).

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.18 NEXUS CONTROL (allowlist, проверка параметров, контроль прав, подтверждение опасных, журнал, отмена; «Проверь установленные версии Python», «Запусти выбранное рабочее окружение»), §6.8 Command Palette (история команд, избранные команды).

## Global Constraints

- Запрещено выполнять произвольный текст через subprocess/PowerShell/CMD (спека §6.18): версии — только через детектор TOOL_SPECS (bounded run_cli); окружение — только по точному/близкому имени существующего профиля автоматизации.
- Запуск сценария автоматизации — ОПАСНОЕ действие: подтверждение (confirm) до выполнения; каждое действие сценария уже проходит PermissionGate внутри run_profile.
- Честность: версия инструмента — фактический вывод CLI или UNAVAILABLE/UNKNOWN; неизвестное окружение — UNKNOWN; детектор упал — FAILED.
- Избранное — персистентно в settings ("fav_commands"); история — чтение из command_history (read-only просмотр).
- GUI не блокируется: run_profile (блочный) — только через ctx.workers.
- Роутер по-прежнему не запускает ничего сам — только формирует action; выполнение через run_search_action.

## Review Focus

- Запрос версии: инструмент не найден → UNAVAILABLE (не «нет версии» и не падение); детектор бросил → FAILED; неразобранные имена → UNKNOWN; «проверь версии» без имён → все инструменты.
- Окружение: точное имя vs регистр vs partial; несколько профилей с похожими именами → детерминированный выбор; несуществующее → UNKNOWN; confirm отклонён → сценарий НЕ запускается.
- run_automation: confirm отклонён → workers не трогает; run_profile выполняется в пуле (не GUI); статус честный (N/M шагов).
- Избранное: toggle персистит; дубликаты не создаются; ★-порядок детерминирован; пустое избранное → обычный порядок.
- История: read-only; известные command id можно выполнить, неизвестные (router-текст) — просмотр; лимит соблюдается.
- Роутер-ветки «версия»/«окружение» не коллидируют с существующими («запусти <программа>» vs «запусти окружение <name>»).

---

### Task 1: NEXUS CONTROL v2 — ветки «версии» и «окружение»

**Files:**
- Modify: `src/nexus/core/control.py`
- Test: `tests/test_control_v2.py` (новый)

**Interfaces:**
- Produces:
  - `CommandRouter(ctx, window, detector=None)` — detector: callable → list[dict] (id/found/version/status/title); default lazy `development.detect_all`.
  - TOOL_NAME_ALIASES: map рус/англ имён → tool id.
  - Ветки роутера:
    - «версия <tools>» / «какая версия <tool>» / «проверь версии[ <tools>]» → статус DONE, текст «Версии: …» с фактическими версиями/UNAVAILABLE/UNKNOWN; detector упал → FAILED; имена не разобраны → UNKNOWN; без имён → все инструменты.
    - «запусти[те] [рабочее] окружение <name>» → поиск профиля в automation_profiles (точное имя, затем COLLATE NOCASE, затем partial); найден → ("run_automation", id) DONE; не найден → UNKNOWN.
  - Роутер НЕ запускает сценарий — только action.
- [ ] **Step 1: RED** — тесты: версия python (инъекция detector, found+version) → DONE текст содержит версию; версия unknown-tool → UNAVAILABLE в тексте; detector raise → FAILED; «проверь версии» без имён → все; «запусти окружение X» (профиль в БД) → ("run_automation", id); точное/регистр/partial; неизвестное имя → UNKNOWN; «запусти окружение» без имени → UNKNOWN.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: NEXUS CONTROL v2 — version query + workspace launch (allowlist, injectable detector)`.

### Task 2: run_automation в run_search_action (подтверждение + пул)

**Files:**
- Modify: `src/nexus/ui/main_window.py` (ветка "run_automation" + импорт confirm)
- Test: `tests/test_control_v2.py` (дополнить)

**Interfaces:**
- Consumes: `automation_center.service.run_profile(ctx, pid)` (блочный, PermissionGate внутри), `confirm` из common.
- Produces: ветка "run_automation": resolve name из БД → confirm («Запустить сценарий «name»?…») → при отказе статус «отменён», workers НЕ трогает; при согласии `ctx.workers.submit(run_profile, ctx, pid, on_result, on_error)` + статус «выполняется…»; on_result → статус «Сценарий «name»: N/M шагов».
- [ ] **Step 1: RED** — тесты: confirm отклонён → run_profile не вызван (monkeypatch-счётчик), статус «отменён»; confirm принят → run_profile вызван через workers (waitUntil статус «шагов»); имя резолвится из БД.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: run_automation action — confirm + worker-thread execution + honest status`.

### Task 3: Расширенный реестр — избранное + история

**Files:**
- Modify: `src/nexus/core/commands.py` (get_favorites/toggle_favorite/recent_commands)
- Modify: `src/nexus/ui/components/command_palette.py` (★ сверху + кнопка избранного + история)
- Test: `tests/test_registry_extended.py` (новый)

**Interfaces:**
- Produces:
  - `get_favorites(ctx) -> list[str]` (config "fav_commands"); `toggle_favorite(ctx, command_id) -> bool` (add/remove, persist, без дублей); `is_favorite(ctx, id) -> bool`.
  - `recent_commands(ctx, limit=10) -> list[dict]` (ts/source/command/status из command_history, newest first).
  - Палитра: `_refill` ставит избранные наверх с «★ »; `toggle_favorite_current()` (кнопка «★»); `show_history()` / кнопка «История» — список recent_commands (read-only; выбор известного command id выполняет его, иначе статус-заметка).
- [ ] **Step 1: RED** — тесты: toggle_favorite персистит + без дублей; get_favorites/is_favorite; recent_commands читает command_history (лимит, порядок); палитра: избранное сверху с ★, toggle_favorite_current меняет порядок, show_history заполняет список recent.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + верификация блоками (NEX-10).**
- [ ] **Step 5: Commit** `feat: extended command registry — persistent favorites + command history in palette`.

### Task 4: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация блоками; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- §6.18: «Проверь установленные версии Python» → ветка «версия»; «Запусти выбранное рабочее окружение» → «запусти окружение» + run_automation с confirm; allowlist (только TOOL_SPECS + automation_profiles), проверка параметров (имя инструмента/профиля), контроль прав (PermissionGate внутри run_profile + confirm), журнал (command_history + activity_log), отмена (confirm отклонён → не запускается; сценарий в пуле с on_error).
- §6.8: избранное (персистентное ★) + история команд (recent_commands, read-only просмотр + выполнение известных).
- Без миграций: избранное в settings, история в command_history.
