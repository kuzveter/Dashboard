# NEXUS MEMORY Implementation Plan (Release 3.0 increment 2, spec §6.17)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Локальная база знаний NEXUS MEMORY: знания (заметки + авто-записи приложений/проектов/AI), теги, связи, история изменений, индексация метаданных файлов по явно выбранным каталогам, экспорт — всё локально, с пользовательским контролем индекса.

**Architecture:** Модуль `src/nexus/modules/nexus_memory/` (store.py — KnowledgeStore, indexer.py — FileIndexer, sync.py — авто-синк каталогов), миграция БД 5 (knowledge_items/knowledge_tags/knowledge_item_tags/knowledge_links/knowledge_changes/indexed_locations/knowledge_files), страница `ui/pages/nexus_memory_page.py` с async-загрузкой через BasePage.run_async, интеграция в module_registry/global_search/CommandRouter/палитру.

**Tech Stack:** Python 3.12, PySide6, SQLite (миграции core/migrations.py), pytest + pytest-qt (offscreen), WorkerPool.stream для индексации.

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.17 NEXUS MEMORY, §1.3 честность, §13 данные, §10 разрешения.

## Global Constraints

- Индексация только метаданных файлов (имя, расширение, размер, mtime) — содержимое не читается вообще (Ruling: строже спеки; семантический поиск и контент — вне v1).
- Сканируются только явно добавленные пользователем каталоги; автоматического обхода дисков нет.
- Стандартные исключения обхода: .git, .venv, __pycache__, node_modules, dist, build, .idea, .vscode.
- У пользователя: просмотр индекса, отключение каталога, удаление индекса, очистка базы, экспорт JSON (спека §6.17).
- Все запросы БД — параметризованные; миграция только через MIGRATIONS; удаление — каскады через FK.
- Длительные операции (скан, синк, поиск) — через ctx.workers, не в GUI-потоке.
- Статусы честности: индекс показывает количество файлов и время скана; при недоступности каталога — честная ошибка, не пустой «успех».

## Review Focus

- Каталог добавлен повторно → не дублируется (UNIQUE path), рескан обновляет, не плодит строки.
- Скан прерывается (cancel) → частичный результат консистентен, indexed_at честный, следующего двойного walk нет.
- Каталог удалён с диска → скан возвращает ошибку «каталог не найден», существующий индекс не молча очищается.
- Один и тот же путь в knowledge_files → UNIQUE(path), upsert не создаёт дубликатов.
- Runaway-индексация: пользователь добавил C:\ → исключения ограничивают, но поток должен оставаться останавливаемым и пул не должен блокироваться насовсем.

---

### Task 1: Миграция 5 + KnowledgeStore

**Files:**
- Modify: `src/nexus/core/migrations.py` (миграция 5)
- Create: `src/nexus/modules/nexus_memory/__init__.py`, `src/nexus/modules/nexus_memory/store.py`
- Test: `tests/test_nexus_memory.py` (новый)

**Interfaces:**
- Produces: `KnowledgeStore(db)`:
  - `add_item(kind: str, title: str, detail: str = "", ref: str = "", path: str = "", source: str = "user") -> int`
  - `update_item(item_id: int, title: str | None = None, detail: str | None = None, note: str | None = None) -> None` — пишет строку в knowledge_changes
  - `delete_item(item_id: int) -> None`
  - `set_note(item_id: int, note: str) -> None` (через update_item)
  - `items(search: str = "", kind: str = "", tag: str = "", limit: int = 300) -> list[dict]`
  - `item(item_id: int) -> dict | None` — c links: list, tags: list, changes: list
  - `link(from_id: int, to_id: int, kind: str = "related") -> None`; `unlink(link_id: int) -> None`
  - `set_tags(item_id: int, tags: list[str]) -> None`; `tags() -> list[dict]` (name, n)
  - `history(item_id: int) -> list[dict]`
  - `export_json() -> dict` (items c tags/links); `clear() -> int` (удаляет items+links+tags, НЕ indexed_locations)
  - `counts() -> dict` (по kind)
  - `find_by_ref(ref: str) -> dict | None`

- [ ] **Step 1: Write the failing test** — migration version()==5; add/update/delete item; история изменений пишется; теги (set_tags дважды — без дублей, tags() с счётчиками); связи link/unlink (запрет self-link); items(search/kind/tag); export_json полный; clear() удаляет всё, счётчик >0; find_by_ref.
- [ ] **Step 2: Run to verify FAIL** (ModuleNotFoundError / version 4).
- [ ] **Step 3: Implement** миграцию 5 и store.
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `feat: DB migration 5 knowledge tables + KnowledgeStore`.

### Task 2: FileIndexer — метаданные файлов

**Files:**
- Create: `src/nexus/modules/nexus_memory/indexer.py`
- Test: `tests/test_nexus_indexer.py` (новый)

**Interfaces:**
- Consumes: KnowledgeStore — не требует; собственные таблицы knowledge_files/indexed_locations.
- Produces: `FileIndexer(db)`:
  - `EXCLUDES: frozenset[str]` (.git, .venv, __pycache__, node_modules, dist, build, .idea, .vscode)
  - `add_location(path: str) -> int` — os.path.isdir иначе ValueError; UNIQUE path (повтор → id существующей)
  - `locations() -> list[dict]` (path, enabled, files, indexed_at)
  - `set_enabled(location_id: int, enabled: bool) -> None`
  - `remove_location(location_id: int) -> None` (cascade files)
  - `scan(location_id: int, cancel: threading.Event | None = None, on_batch=None, batch: int = 200) -> dict` — os.walk с пропусками EXCLUDES; upsert knowledge_files по UNIQUE(path); возвращает {"files": n, "scanned": bool, "cancelled": bool}; каталог исчез → FileNotFoundError с честным текстом
  - `search_files(query: str, location_id: int | None = None, limit: int = 200) -> list[dict]` (по имени, LIKE с escape, limit)
  - `indexed_stats() -> dict` (locations, files)

- [ ] **Step 1: Write the failing test** — tmp-структура (a/b/c.txt, .git/x, node_modules/y, big.bin); add_location + повтор (тот же id); scan считает 2-3 файла без .git/node_modules; search_files находит по подстроке имени; set_enabled(False) — scan() поднимает ValueError «отключён»; remove_location каскадом чистит файлы; cancel до скана → cancelled=True, files==0; отсутствующий каталог → FileNotFoundError.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** indexer (генератор walk-партий, executemany-батчи с INSERT OR REPLACE, cancel-проверка на каждый каталог os.walk).
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `feat: FileIndexer — metadata-only file index over user-selected directories`.

### Task 3: Авто-синк каталогов + интеграция поиска и роутера

**Files:**
- Create: `src/nexus/modules/nexus_memory/sync.py`
- Modify: `src/nexus/core/search.py` (knowledge-источники)
- Modify: `src/nexus/core/control.py` (команда «что ты знаешь про X» + алиас страницы в MODULE_ALIASES)
- Test: `tests/test_nexus_sync.py` (новый)

**Interfaces:**
- Consumes: ctx.apps.list(), ctx.projects.list(), ctx.ai.models(); KnowledgeStore.
- Produces: `sync_references(store, apps, projects, ai) -> dict` {"apps": n, "projects": n, "models": n} — идемпотентно: по ref="app:<id>"/"project:<id>"/"model:<name>" — обновляет title/detail, не плодит строки; source='auto'.
  - global_search: добавляет knowledge_items (kind note, топ-5, action ("page","nexus_memory")) и knowledge_files (топ-5, action ("open_path", path)) — источник не ломает поиск при ошибке.
  - Router: «что ты знаешь про <q>» / «база знаний <q>» → поиск по store.items + search_files, честный текст с количеством, action ("page", "nexus_memory"); MODULE_ALIASES["nexus_memory"] = "базу знаний база знаний память знания".

- [ ] **Step 1: Write the failing test** — sync дважды → counts не растут, items(ref="app:1") обновлён; global_search находит заметку и индексный файл (monkeypatch ctx.apps.list пустым и добавив item/file вручную); router «что ты знаешь про test» → DONE, action page, в тексте количество находок; router «открой базу знаний» → nexus_memory.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `feat: knowledge auto-sync of apps/projects/models + search & router integration`.

### Task 4: Страница Nexus Memory — «Знания» (async)

**Files:**
- Modify: `src/nexus/core/module_registry.py` (ModuleInfo("nexus_memory", "Nexus Memory", 15, "Локальная база знаний: заметки, связи, индекс файлов", True) перед settings)
- Modify: `src/nexus/ui/main_window.py` (factory nexus_memory)
- Create: `src/nexus/ui/pages/nexus_memory_page.py`
- Test: `tests/test_nexus_memory_page.py` (новый)

**Interfaces:**
- Consumes: KnowledgeStore, FileIndexer (в AppContext: `ctx.memory = KnowledgeStore(db)`, `ctx.fileindex = FileIndexer(db)` — добавить в application.py), run_async.
- Produces: `NexusMemoryPage(ctx)`: on_show() — async: sync_references + items; поле поиска (debounce не нужен — кнопка/returnPressed), фильтр kind QComboBox («Все» + kinds), таблица (Иконка-kind, Название, Тип, Теги, Обновлено); кнопки «Добавить заметку…», «Удалить», «Связать с выбранным…», поле заметки (QPlainTextEdit + «Сохранить заметку»), история изменений (QListWidget) и теги (QLineEdit через запятую + «Сохранить теги»).

- [ ] **Step 1: Write the failing test** — mini_ctx (tmp AppContext); страница строится; on_show заполняет таблицу (qtbot.waitUntil по rowCount); поиск по подстроке фильтрует; add_note через метод страницы добавляет item kind=note и таблица обновляется; set_note пишет заметку и история >0; registry знает nexus_memory; MainWindow строит страницу и show_page("nexus_memory") работает.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** (страница + ctx.memory/ctx.fileindex + registry + factory; AppContext важно: только атрибуты, никакой логики).
- [ ] **Step 4: Run to verify PASS** + полный прогон (старые тесты не должны сломаться от нового раздела: smoke test_all_pages_navigable_and_bged учит MODULES — новый раздел должен навигироваться).
- [ ] **Step 5: Commit** `feat: Nexus Memory page — knowledge list, notes, tags, links, history (async on_show)`.

### Task 5: Страница — «Индексация» + экспорт

**Files:**
- Modify: `src/nexus/ui/pages/nexus_memory_page.py` (вторая вкладка + экспорт)
- Test: `tests/test_nexus_memory_page.py` (дополнить)

**Interfaces:**
- Consumes: FileIndexer.scan через ctx.workers.stream (cancel-able), run_async для locations/stats; PermissionGate не нужен (WRITE_FILES? — индекс пишет только в БД NEXUS; Ruling: gate не нужен, но добавление каталога логируется в activity_log через db.log_activity).
- Produces: вкладка «Индексация»: таблица locations (Путь, Вкл, Файлов, Скан), кнопки «Добавить каталог…» (QFileDialog.getExistingDirectory), «Отключить/Включить», «Удалить», «Пересканировать» (stream + cancel при закрытии страницы/повторном запуске, прогресс «Скан: N файлов»), «Искать в файлах» (поиск по имени в выбранном location или всех), «Экспорт JSON…» (QFileDialog.getSaveFileName → ctx.memory.export_json → json.dump), «Очистить базу знаний…» (confirm + ctx.memory.clear()).

- [ ] **Step 1: Write the failing test** — добавление каталога через метод add_location_ui(path) (без диалога): таблица показывает путь, 0 файлов; scan запускается и завершается (waitUntil files>0 и текст статуса содержит «файлов»); поиск в файлах находит; export_ui(path) создаёт валидный JSON с ключом items; clear_ui с confirm=None очищает items но locations остаются.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify PASS** + полный прогон.
- [ ] **Step 5: Commit** `feat: Nexus Memory indexing tab — add/disable/rescan locations, file search, JSON export`.

### Task 6: Документация + полный цикл релиза

**Files:**
- Modify: `docs/CHANGELOG.md`, `PROJECT_STATUS.md`, `docs/04_modules.md`, `docs/06_database.md` (таблицы миграции 5), `NEXUS_DESK_RELEASE/RELEASE_NOTES.md`
- [ ] Полный прогон pytest; PyInstaller rebuild; robocopy portable; живой запуск EXE; коммит; push (если credentials доступны — при отказе честно зафиксировать и оставить локально); обновить память проекта.

## Self-review notes

- Спека §6.17 покрыта: поиск по названиям/метаданным (items+search_files), связи, теги, заметки, история изменений, индексация выбранных каталогов, просмотр/исключение/удаление индекса, очистка, экспорт. Семантический поиск — опция спеки, не реализуется (Ruling).
- NEXUS DESK честность: индексные записи — реальные метаданные os.walk; никаких фиктивных «знаний».
