# Dependency Intelligence Deepening Implementation Plan (Release 3.0 increment 6, spec §6.4)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Углубить Dependency Intelligence: связатьdetектированный стек проекта (Project Station `techs`) с инструментами/компиляторами, найти venv, показать отсутствующие компоненты и конфликты версий в PATH. Read-only: PATH/среду не изменяет, ничего не устанавливает.

**Architecture:** `modules/dependency_intelligence/service.py` (чистые функции с инъекцией tools/runner), вкладка «Зависимости» в `developer_center_page.py` (дом §6.4/§6.9), роутер-команда. Небольшое additive-расширение `TOOL_SPECS` в `adapters/development.py` (go/php/docker). Без миграций БД.

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.4 DEPENDENCY INTELLIGENCE (поиск зависимостей, версии, расположение, анализ PATH, конфликтующие версии, связь инструментов с проектами, доступность компиляторов, отсутствующие компоненты; PATH/среду не менять).

## Global Constraints

- Read-only: PATH и переменные среды не изменяются; инструменты не устанавливаются/не удаляются.
- Честность: инструмент, не покрытый детектором, не заявляется как «отсутствует» — либо детектируется (расширение TOOL_SPECS), либо помечается «не детектируется NEXUS».
- venv-детект — только filesystem (pyvenv.cfg / Scripts/python.exe), без запуска python.
- Конфликты версий — только для дубликатов из path_conflicts (ограниченно), bounded runner.
- GUI не блокируется: анализ через ctx.workers / run_async.
- Стек проекта берётся из существующих `techs` Project Station (не дублировать маркеры).

## Review Focus

- Проект без techs / пустой techs → честный «стек не определён», не падение.
- Требуемый инструмент не найден (found=False) → в missing, с честным статусом; не «отсутствует», если детектор его не покрывает.
- venv: .venv без pyvenv.cfg, venv с Scripts/python.exe, отсутствующий каталог → честный результат/None.
- version_conflicts: дубликат с одинаковыми версиями → не конфликт; один путь с неверной версией (rc!=0) → честный пропуск; инъекция runner.
- C++/Unity → компилятор (msvc/cmake) в required; недоступный msvc → honest missing.
- Вкладка не ломает существующие тесты developer_center/smoke.

---

### Task 1: dependency_intelligence service + TOOL_SPECS extension

**Files:**
- Modify: `src/nexus/adapters/development.py` (добавить go/php/docker в TOOL_SPECS)
- Create: `src/nexus/modules/dependency_intelligence/__init__.py`, `service.py`
- Test: `tests/test_dependency_service.py` (новый)

**Interfaces:**
- Produces:
  - `TECH_TOOLS: dict[str, list[str]]` — стек → требуемые tool id (Python→python+pip, JavaScript→node+npm, Java→java, C++→cmake+msvc, Rust→cargo+rustc, Go→go, PHP→php, Docker→docker, Unity→[], Git→git).
  - `find_venv(project_path) -> dict | None` — {path, kind: ".venv"/"venv"/"env", python_version?} из pyvenv.cfg; None если нет.
  - `analyze_project(project, tools_by_id, msvc_found) -> dict` — {stack, venv, required, available, missing, compilers, status}; missing = требуемые, но не available; compilers = для C++/Unity проверка msvc/cmake/rustc.
  - `dependency_report(projects, tools, msvc) -> list[dict]` — по каждому проекту.
  - `version_conflicts(duplicates, runner) -> list[dict]` — для дубликатов exe из path_conflicts: версии через runner ([path,"--version"], stdout+stderr), 2+ различных → конфликт {tool, versions}.
- [ ] **Step 1: RED** — тесты: find_venv (.venv с pyvenv.cfg, venv с Scripts/python.exe, нет → None); analyze_project (Python-проект с python+pip available → missing пуст; C++ без msvc → missing содержит msvc; пустой techs → status «стек не определён»); dependency_report на 2 проектах; version_conflicts (разные версии → конфликт, одинаковые → нет, rc!=0 → пропуск) с инъекцией runner; TOOL_SPECS содержит go/php/docker.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: dependency intelligence service — project↔tools linking, venv, missing components, version conflicts`.

### Task 2: UI «Зависимости» + роутер

**Files:**
- Modify: `src/nexus/ui/pages/developer_center_page.py` (вкладка «Зависимости»)
- Modify: `src/nexus/core/control.py` (команда «зависимости проекта»/«зависимости» → developer_center)
- Test: `tests/test_dependency_tab.py` (новый)

**Interfaces:**
- Produces: вкладка «Зависимости» в DeveloperCenterPage — таблица (Проект, Стек, venv, Требуется, Отсутствуют, Статус) + кнопка «Анализировать зависимости» (run_async key="deps": ctx.projects.list() + detect_all + detect_msvc → dependency_report); честный статус; «не детектируется» для непокрытых инструментов. Роутер: «зависимости проекта», «зависимости», «что нужно для проекта» → developer_center.
- [ ] **Step 1: RED** — тесты: вкладка существует; анализ заполняет таблицу (подставные projects/detect_all/detect_msvc через monkeypatch); роутер-команды; существующие страницы не сломаны.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + верификация половинами (NEX-10).**
- [ ] **Step 5: Commit** `feat: dependency intelligence tab — project stack ↔ tools, missing components`.

### Task 3: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация половинами; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- §6.4: связь инструментов с проектами (analyze_project/dependency_report из techs), проверка версий (detect_tools + version_conflicts), расположение (path из tools), анализ PATH + конфликтующие версии (path_conflicts + version_conflicts), доступность компиляторов (compilers: msvc/cmake/rustc), отсутствующие компоненты (missing). PATH/среду не меняем.
- Честность: непокрытые инструменты не заявляются «отсутствующими» (TOOL_SPECS расширен go/php/docker; остальное — «не детектируется»).
