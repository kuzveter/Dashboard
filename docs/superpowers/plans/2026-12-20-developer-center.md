# Environment & Developer Center Implementation Plan (Release 3.0 increment 4, spec §6.4/§6.9/§6.10)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Единый раздел «Environment & Developer Center»: детекция инструментов разработки (пути, версии, конфликты PATH), git-статус проектов, быстрый запуск терминала/IDE/папки. Read-only по инструментам: ничего не устанавливается, не удаляется, PATH не меняется.

**Architecture:** `adapters/development.py` — детекция (shutil.which + bounded CLI-runner с временными файлами и kill по таймауту, паттерн `_ps`); страница `ui/pages/developer_center_page.py` (3 вкладки, всё через ctx.workers); registry/router/palette wiring. Без миграций БД (журнал — существующий activity_log).

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.4 DEPENDENCY INTELLIGENCE, §6.9 ENVIRONMENT CENTER, §6.10 DEVELOPER CENTER.

## Global Constraints

- Не менять PATH и переменные среды; не устанавливать/удалять инструменты (спека §6.4/§6.9).
- Не предполагать Git у всех проектов; git-статус только для существующих путей (иначе честный UNKNOWN/нет).
- Все CLI-вызовы — bounded: временные файлы вместо пайпов + kill по таймауту (lesson NEX-10/_ps); в GUI-потоке не выполнять.
- Источники честности: версия/путь — фактический вывод CLI или реестра/PATH; недоступное — UNAVAILABLE/UNKNOWN.
- GUI-тесты — pytest-qt, qapp fixture, без модальных диалогов в проверяемых путях.
- Быстрый запуск (терминал/IDE/папка) — только явное действие пользователя; журнал в activity_log.

## Review Focus

- CLI не найден / таймаут / нечитаемый вывод → честный UNAVAILABLE/UNKNOWN, не падение и не пустая «успешная» строка.
- Версии с мусором в stderr/stdout (git пишет «warning:») → парсер терпим, версия из первой осмысленной строки.
- MSVC/Windows SDK без vswhere → UNAVAILABLE с понятной причиной.
- Проект с пробелами/кириллицей в пути → git_status работает (список аргументов, не shell-строка).
- Повторный «Обновить» при выполняющейся загрузке → guard, как в других разделах.
- Отмена загрузки при уходе со страницы (hideEvent), если операция stream.

---

### Task 1: adapters/development.py — детекция инструментов и PATH

**Files:**
- Create: `src/nexus/adapters/development.py`
- Test: `tests/test_development_detect.py` (новый)

**Interfaces:**
- Produces:
  - `run_cli(args: list[str], timeout: int = 15) -> tuple[int, str]` — bounded runner (temp files + kill, паттерн `_ps`);
  - `TOOL_SPECS: list[dict]` (id, title, exe candidates, version_arg, version_regex);
  - `detect_tools(runner=run_cli) -> list[dict]` — {id, title, found: bool, version, path, source: "PATH"|"registry"|"UNKNOWN", status}; source «registry» только для MSVC (vswhere), остальные — PATH-which; не найден → found=False, status="UNAVAILABLE";
  - `path_conflicts() -> dict` — {duplicates: list[dict] (exe-имя → список путей в PATH), entries: list[str]};
  - `git_status(path: str) -> dict` — {path, is_repo: bool, branch, dirty: int, ahead, behind, last_commit} (нет репозитория → is_repo=False, остальные None; не git-каталог — честно).
- [ ] **Step 1: RED** — тесты с подставным runner (детекция: найден/не найден/мусор в выводе; path_conflicts на подставном os.environ; git_status на реальном временном репозитории (git init/commit — если git есть, иначе skip), и на не-репозитории).
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement** адаптер.
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: development adapter — tool detection, PATH conflicts, git status`.

### Task 2: Страница + интеграции

**Files:**
- Modify: `src/nexus/core/module_registry.py` (ModuleInfo("developer_center", "Environment & Developer", 15, "Инструменты разработки, версии, PATH, git-статус проектов", True))
- Modify: `src/nexus/ui/main_window.py` (factory)
- Create: `src/nexus/ui/pages/developer_center_page.py`
- Modify: `src/nexus/core/control.py` (алиасы «окружение инструменты developer», команда «проверь окружение» → page)
- Test: `tests/test_developer_page.py` (новый)

**Interfaces:**
- Produces: `DeveloperCenterPage(ctx)`:
  - Вкладка «Инструменты»: async detect_tools (run_async key="tools"), таблица (Инструмент, Версия, Путь, Статус); «Обновить»; конфликты PATH — под-таблица или текст.
  - Вкладка «Проекты»: таблица проектов (ctx.projects.list), «Обновить git-статус» — stream/по одному run_async per project с guard-ключом per-project; быстрые кнопки: «Терминал», «VS Code», «Открыть папку» — через platform_utils, журнал в activity_log.
  - Вкладка «PATH»: записи PATH (таблица), дубликаты exe-имён подсвечены текстом.
  - hideEvent не нужен (run_async без stream) — guard ключом достаточно.
- [ ] **Step 1: RED** — страница строится; detect подставным runner → таблица; git-статус проекта (fake projects.list + monkeypatch git_status); быстрые кнопки логируют; роутер-команда; registry; show_page.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + полный прогон половинами** (NEX-10: две половины файлов).
- [ ] **Step 5: Commit** `feat: Environment & Developer Center page — tools, PATH, project git status`.

### Task 3: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; прогон половинами; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- §6.4: поиск зависимостей (детекция), версии (run_cli), расположение (path), анализ PATH (path_conflicts + дубликаты), связь с проектами (git-статус по путям), доступность компиляторов (MSVC через vswhere), отсутствующие компоненты (UNAVAILABLE-строки). Не меняем PATH.
- §6.9: версии, путь, статус, источник обнаружения, связка с проектами (вкладка «Проекты»), CLI-доступность (found), базовая проверка (version-вывод). Не устанавливаем/не удаляем.
- §6.10: список проектов, связанные инструменты (через статус проекта), git-статус, быстрый запуск IDE/терминала/папки; не предполагаем git у всех; исходники не трогаем.
