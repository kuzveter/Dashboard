# Storage Intelligence Implementation Plan (Release 3.0 increment 3, spec §6.1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Анализ занятого места: размеры подкаталогов, поиск больших файлов, поиск потенциальных дубликатов (потоковый SHA-256 по запросу) — в выбранном пользователем каталоге, без удаления файлов.

**Architecture:** `modules/storage_intelligence/service.py` (чистые функции/класс Scanner, cancel-able генераторы), страница `ui/pages/storage_intelligence_page.py` (3 вкладки, workers.stream + run_async), registry/router/palette wiring. Без миграций БД (результаты — транзиентные, честные).

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.1 STORAGE INTELLIGENCE, §1.3 честность, §19 правила.

## Global Constraints

- Дубликаты: запуск только по явному запросу пользователя на выбранном каталоге; исключения .git/.venv/__pycache__/node_modules/dist/build/.idea/.vscode (те же EXCLUDES, что в FileIndexer).
- Файлы никогда не удаляются автоматически; никакого UI удаления в v1 — только просмотр и открытие расположения.
- Хеширование потоковое (чанки по 1 МБ), без чтения целого файла в память; параллелизм не выше пула (4).
- Длительные операции — workers.stream с cancel; GUI не блокируется.
- «Растущие каталоги» — честно отложены (нужна история сканов): статус UNKNOWN в UI.
- Все запросы к диску — только в выбранных пользователем каталогах.

## Review Focus

- Каталог исчез/недоступен во время обхода → честная ошибка/пропуск файла, не падение и не выдуманные данные.
- Отмена скана/дубликатов → частичный результат помечен «ПРЕРВАН», не подделывает завершение.
- Пустой каталог / файлы нулевого размера в дубликатах (пустые файлы — все «дубликаты», осмысленно ли?) → решение: пустые файлы исключаются, статус честный.
- Большой файл (>1 ГБ) — хеширование чанками не съедает память.
- Повторный запуск дубликатов во время выполнения → guard как в Nexus Memory.

---

### Task 1: Scanner — размеры каталогов и большие файлы

**Files:**
- Create: `src/nexus/modules/storage_intelligence/__init__.py`, `src/nexus/modules/storage_intelligence/service.py`
- Test: `tests/test_storage_service.py` (новый)

**Interfaces:**
- Produces: `EXCLUDES` (импорт из nexus_memory.indexer), `class Scanner`:
  - `dir_sizes(root: str, cancel=None, on_batch=None) -> dict` — {подкаталог (только верхний уровень): bytes}; ошибки доступа → пропуск с записью в результат {"skipped": [paths]}; корень не существует → FileNotFoundError
  - `large_files(root: str, min_mb: float = 100, top: int = 50, cancel=None) -> list[dict]` (path, size_bytes, mtime) — потоковый обход, сортировка по размеру, top
  - `total_size(root: str, cancel=None) -> int`

- [ ] **Step 1: Write the failing test** — tmp-дерево с известными размерами; dir_sizes учитывает вложенность, пропускает EXCLUDES-каталоги; large_files с min_mb фильтром и top; cancel до старта → пустой результат + cancelled; отсутствующий каталог → FileNotFoundError.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `feat: Storage Intelligence scanner — dir sizes and large files`.

### Task 2: Scanner — дубликаты (потоковый SHA-256)

**Files:**
- Modify: `src/nexus/modules/storage_intelligence/service.py`
- Test: `tests/test_storage_service.py` (дополнить)

**Interfaces:**
- Consumes: EXCLUDES.
- Produces: `Scanner.find_duplicates(root: str, cancel=None, on_progress=None, hash_chunk: int = 1024*1024) -> dict` — {"groups": [[{path, size_bytes}...], ...] (только группы ≥2), "scanned_files": n, "cancelled": bool, "wasted_bytes": int}: шаг 1 — группировка по размеру (размер >0); шаг 2 — только для групп-кандидатов потоковый SHA-256 (chunked); пустые файлы исключены; размер файла меняется между stat и хешированием → файл пропускается с честной записью.

- [ ] **Step 1: Write the failing test** — одинаковые файлы в двух подкаталогах → одна группа из 2; уникальный файл не попадает; пустые файлы не считаются; cancel после первого батча → cancelled; on_progress вызывается.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `feat: duplicate detection — size groups + streaming SHA-256, on-demand only`.

### Task 3: Страница + интеграции

**Files:**
- Modify: `src/nexus/core/module_registry.py` (ModuleInfo("storage_intelligence", "Storage Intelligence", 15, "Анализ занятого места, большие файлы, дубликаты", True) после nexus_memory)
- Modify: `src/nexus/ui/main_window.py` (factory)
- Create: `src/nexus/ui/pages/storage_intelligence_page.py`
- Modify: `src/nexus/core/control.py` (MODULE_ALIASES + команда «найди большие файлы»/«покажи большие файлы» → page)
- Test: `tests/test_storage_page.py` (новый)

**Interfaces:**
- Produces: `StoragePage(ctx)`:
  - Вкладка «Обзор»: выбор каталога (QLineEdit + «Обзор»), async `dir_sizes` → таблица (Каталог, Размер), total; честная строка «Растущие каталоги: UNKNOWN (нужна история сканов)».
  - Вкладка «Большие файлы»: min_mb QSpinBox, async large_files → таблица (Путь, Размер, Изменён), кнопка «Открыть расположение», cancel.
  - Вкладка «Дубликаты»: выбор каталога, «Найти дубликаты…» (guard от повторного запуска, cancel), таблица групп (Группа, Файлы, Суммарный размер, Путь), статус «N групп-кандидатов, M файлов просканировано» / «ПРЕРВАН»; никакого удаления.
  - Роутер: «найди большие файлы» → ("page", "storage_intelligence"); алиасы «место на диске хранилище дубликаты большие файлы».

- [ ] **Step 1: Write the failing test** (qtbot/qapp; без модальных диалогов в проверяемых путях): страница строится; обзор async заполняет таблицу; большие файлы фильтруются по min_mb; дубликаты находятся (метод run_duplicates_ui(dir)), guard при повторном запуске; show_page("storage_intelligence") в MainWindow; роутер-команда.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify PASS + полный прогон.**
- [ ] **Step 5: Commit** `feat: Storage Intelligence page — overview, large files, duplicates (cancel-able)`.

### Task 4: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; полный прогон; PyInstaller; robocopy; живой запуск EXE; коммит; push (при наличии credentials — иначе честно локально); память проекта.

## Self-review

- §6.1 покрыто: свободное место (обзор + total), большие файлы, большие папки (dir_sizes), структура занятого места, дубликаты (on-demand, потоковое хеширование, отменяемо, без удаления). «Растущие каталоги» и «распределение с историей» — честный UNKNOWN (нет накопленных сканов).
