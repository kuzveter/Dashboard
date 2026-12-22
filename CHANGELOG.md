# CHANGELOG — NEXUS DESK

## 3.0.0-dev — 2026-12-20 (Release 3.0, инкремент 1)

### Добавления

- **PyQtGraph**: `ui/components/chart.py` переписан на pyqtgraph 0.14 (решение пользователя от 2026-12-20; прежнее решение «pyqtgraph НЕ добавлять» отменено). Публичный API LineChart сохранён (set_series/fixed_max/unit), фон прозрачен под тему, downsampling+clipToView. Зависимости: pyqtgraph>=0.13, pytest-qt>=4.2.
- **Асинхронный on_show** (спека 3.0 §11/§19.16, закрыта UX-заметка KNOWN_ISSUES): `BasePage.run_async(ctx, fn, on_result, on_error, key)` — busy-guard «одна задача на секцию»; Windows Control (сеть/автозагрузка/службы/звук/компоненты) и System Monitor (чтение SQLite-истории графика) больше не блокируют GUI-поток при первом показе.
- **Command Palette (Ctrl+K)** (спека 3.0 §6.8): `ui/components/command_palette.py` + `core/commands.py` — CommandRegistry (15 команд-разделов с русскими алиасами, переключение темы), история выполнения в command_history, выполнение через единый run_search_action.
- **NEXUS CONTROL v1** (спека 3.0 §6.18): `core/control.py` — CommandRouter со строгим allowlist («открой <раздел>», «покажи загрузку CPU/RAM/GPU», «запусти <программа>», «найди <запрос>», «ошибки за сегодня»); без subprocess и LLM; произвольный текст — честный UNKNOWN, ничего не выполняется; каждая команда журналируется. Fallback палитры: «Выполнить: …».
- **Миграция БД 4**: таблица command_history (+индекс по ts).

### Добавления (NEXUS MEMORY, инкремент 2)

- **NEXUS MEMORY** (спека 3.0 §6.17): локальная база знаний — заметки, авто-записи приложений/проектов/AI-моделей (source='auto', идемпотентный sync по ref), теги, связи, история изменений. `modules/nexus_memory/`: store.py (KnowledgeStore), indexer.py (FileIndexer), sync.py.
- **Индексация файлов по метаданным**: только явно добавленные пользователем каталоги; содержимое файлов не читается вовсе; стандартные исключения (.git, .venv, __pycache__, node_modules, dist, build, .idea, .vscode); скан отменяемый, батчевый, upsert-с-очисткой устаревших записей (индекс не пустеет на время перескана); отмена не подделывает время скана; повторный скан без завершённого предыдущего отклоняется; уход со страницы останавливает скан; честные статусы (отсутствующий каталог → FileNotFoundError, отключённый → отказ).
- **Миграции БД 5–6**: knowledge_items/knowledge_tags/knowledge_item_tags/knowledge_links/knowledge_changes/indexed_locations/knowledge_files (5); пересборка knowledge_files с UNIQUE(location_id, path) — владение файлом на каталог, перекрывающиеся каталоги не крадут записи друг друга (6). SCHEMA_VERSION=6.
- **Страница Nexus Memory**: вкладка «Знания» (поиск, фильтр типов, заметки, теги, связи, история, удаление), вкладка «Индексация» (добавить/включить-отключить/удалить каталог, пересканировать с отменой, поиск по имени файла, экспорт JSON, очистка базы). Всё через ctx.workers — GUI не блокируется.
- **Интеграции**: global_search («Знание», «Файл (индекс)»), Command Router («что ты знаешь про X», «открой базу знаний»), Command Palette (open:nexus_memory).

### Добавления (STORAGE INTELLIGENCE, инкремент 3)

- **Storage Intelligence** (спека 3.0 §6.1): `modules/storage_intelligence/service.py` — Scanner: размеры подкаталогов верхнего уровня (потоковый обход, исключения .git/.venv/__pycache__/node_modules/dist/build/.idea/.vscode, пропущенные каталоги честно перечислены), большие файлы (топ-50 с порогом в МБ), поиск потенциальных дубликатов — только по явному запросу на выбранном каталоге: группировка по размеру → потоковый SHA-256 чанками 1 МБ только для кандидатов; пустые файлы не считаются дубликатами; исчезнувшие файлы честно пропускаются. Файлы никогда не удаляются.
- **Страница Storage Intelligence**: «Обзор» (размеры подкаталогов + итог; «растущие каталоги» — честный UNKNOWN, история сканов не накапливается), «Большие файлы» (порог, топ, открытие расположения), «Дубликаты» (группы с суммарным «лишним» объёмом, отмена, guard от параллельного запуска). Всё через workers.stream/run_async — GUI не блокируется.
- **Интеграции**: раздел в навигации (registry), NEXUS CONTROL («найди большие файлы», «открой хранилище»), Command Palette. Без миграций БД.

### Добавления (ENVIRONMENT & DEVELOPER CENTER, инкремент 4)

- **Environment & Developer Center** (спека 3.0 §6.4/§6.9/§6.10): `adapters/development.py` — детекция инструментов разработки (Python, pip, Git, Node.js, npm, Java, Maven, Gradle, Cargo, Rustc, CMake, Ninja, .NET, NVIDIA SMI, MSVC через vswhere): путь, версия из фактического вывода CLI, статус OK/UNKNOWN/UNAVAILABLE, источник PATH/registry; bounded CLI-runner (временные файлы + kill по таймауту, паттерн `_ps` — урок NEX-10); анализ PATH с дубликатами отслеживаемых exe; git-статус проектов (ветка, изменённые файлы, ahead/behind, последний коммит; не-репозиторий — честный статус).
- **Страница «Environment & Developer»**: «Инструменты» (детекция + конфликты PATH), «Проекты» (git-статус async, быстрый запуск терминала/VS Code/папки — только явное действие, журнал в activity_log), «PATH» (записи + дубликаты). Read-only: ничего не устанавливается, не удаляется, PATH не изменяется.
- **Интеграции**: раздел в навигации, NEXUS CONTROL («проверь окружение», «где <инструмент>», «открой инструменты»), Command Palette. Без миграций БД.

### Добавления (BOOT ANALYZER / NETWORK INTELLIGENCE / RESOURCE PLANNER, инкремент 5)

- **Boot Analyzer** (спека 3.0 §6.3): `adapters/boot_analyzer.py` — анализ автозагрузки (наличие exe, класс расположения system/user/suspicious, достоверность) + влияние на запуск из event log Microsoft-Windows-Diagnostics-Performance (события 100/101/102) с честным «недоступно» при отсутствии прав; рекомендации без автоматических действий. Вкладка «Boot Analyzer» в Windows Control.
- **Network Intelligence** (спека 3.0 §6.12): `adapters/network_intel.py` — активные соединения (psutil.net_connections + имена процессов, честный пропуск при AccessDenied), прослушиваемые порты, трафик адаптеров (net_io_counters pernic); только просмотр, без сканирования устройств и перехвата трафика. Вкладка «Сеть» в System Monitor.
- **Resource Planner** (спека 3.0 §6.11): `modules/resource_planner/service.py` — парсинг метаданных GGUF (архитектура, block_count, embedding_length, head_count[_kv], key_length) и честные ОЦЕНКИ VRAM/RAM (вес файла + KV-кэш из метаданных + накладные расходы), возможность GPU/CPU-запуска с ограничениями; не-GGUF/нет размера → UNKNOWN с объяснением; модель не запускается. Вкладка «Resource Planner» в AI Command Center.
- **Интеграции**: роутер NEXUS CONTROL («проанализируй загрузку»→Windows Control, «сетевые соединения»→System Monitor, «ресурсы модели»→AI Center). Без миграций БД, без новых пунктов навигации (вкладки в существующих разделах, спека §4).

### Добавления (DEPENDENCY INTELLIGENCE — углубление, инкремент 6)

- **Dependency Intelligence** (спека 3.0 §6.4): `modules/dependency_intelligence/service.py` — связь стек-маркеров проекта (Project Station `techs`) с инструментами/компиляторами: `TECH_TOOLS` (Python→python+pip, JavaScript→node+npm, Java→java, C++→cmake+msvc, Rust→cargo+rustc, Go→go, PHP→php, Docker→docker, Git→git), `find_venv` (filesystem-only: pyvenv.cfg / Scripts/python.exe, без запуска интерпретатора), `analyze_project` (available/missing/compilers, честные статусы ok/partial/missing/no-stack), `dependency_report`, `version_conflicts` (для дубликатов PATH: версии через bounded runner, 2+ различных → конфликт).
- **TOOL_SPECS расширен** go/php/docker (`adapters/development.py`) — непокрытые инструменты не заявляются «отсутствующими».
- **Вкладка «Зависимости»** в Environment & Developer Center: таблица (Проект, Стек, venv, Требуется, Отсутствуют, Статус) + «Анализировать зависимости» (run_async) + конфликты версий в статусе. Read-only: PATH/среда не изменяются, ничего не устанавливается.
- **Интеграции**: роутер NEXUS CONTROL («зависимости проекта», «зависимости», «что нужно для проекта» → Environment & Developer). Без миграций БД.

### Добавления (NEXUS CONTROL v2 + расширенный реестр команд, инкремент 7)

- **NEXUS CONTROL v2** (спека 3.0 §6.18): `core/control.py` — ветка «версия <инструмент>» / «проверь версии» (честный отчёт версий из детектора TOOL_SPECS, инъекция detector для тестов; UNAVAILABLE/UNKNOWN/FAILED без выдуманных чисел) и ветка «запусти [рабочее] окружение <name>» (поиск профиля автоматизации: точное/регистр/partial; action ("run_automation", id); роутер не запускает сам). TOOL_NAME_ALIASES (рус/англ → tool id).
- **run_automation** в `run_search_action`: подтверждение (опасное действие) до запуска, `workers.submit(run_profile, on_result, on_error, ctx, pid)` — execução в пуле, статус «N/M шагов»; каждое действие сценария проходит PermissionGate внутри run_profile.
- **Расширенный реестр команд** (спека 3.0 §6.8): `core/commands.py` — персистентное избранное (settings "fav_commands", без миграций: get_favorites/is_favorite/toggle_favorite) и история команд (recent_commands из command_history, newest first). Палитра: ★-кнопка (избранное наверх), «История» (read-only просмотр).
- **Исправлен системный баг конвенции `WorkerPool.submit(fn, on_result, on_error, *args)`**: три вызова передавали аргументы fn позиционно в on_result/on_error → TypeError «multiple values» — кнопки «Запустить» (Automation Center), «Создать копию»/«Восстановить» (Backup Center) были сломаны и не покрыты тестами. Починены все три + регресс-тесты.

### Добавления (ГРАФ СУЩНОСТЕЙ / СВЯЗИ ДАННЫХ, инкремент 9)

- **Entity Graph / связи данных** (спека 3.0 §6 — NEXUS как связанная цифровая среда): `modules/entity_graph/service.py` — `build_graph(ctx)` строит граф из РЕАЛЬНЫХ данных базы знаний: узлы = `knowledge_items` (приложения, проекты, AI-модели, заметки, проиндексированные файлы — через автосинк), рёбра = явные связи (`knowledge_links`) + общие теги (производные, pairwise с cap на группу во избежание O(n²)); рёбра неориентированные (по одному на пару, link приоритетнее tag — дедуп); `related(ctx, item_id)` — соседи сущности; `stats(ctx)`. Read-only, без миграций (производное от существующих таблиц).
- **Страница Entity Graph**: визуальный граф (QGraphicsView, круговой layout; узлы — подписи, рёбра — линии: явные связи сплошные, общие теги пунктирные) + таблица связей (Откуда→Связь→Куда) с фильтром relation + related-поиск (выбор сущности → соседи) + статус «Узлов/Связей/пропущено групп тегов» или «Граф пуст». on_show автосинкает каталоги в базу знаний (идемпотентно) затем строит граф через run_async.
- **Интеграции**: registry-модуль «Entity Graph», роутер NEXUS CONTROL («граф сущностей»/«связи данных»/«граф»/«entity graph» + алиас «граф» для «открой граф»), Command Palette (MODULE_KEYWORDS).

### Углубления (ГРАФ СУЩНОСТЕЙ — рантайм-узлы, 2026-12-20)

- **Entity Graph — углубление**: `build_graph(ctx, include_runtime=True)` включает рантайм-узлы — детектированные инструменты разработки (kind `tool`, все найденные), активные процессы (kind `process`, топ-40 по памяти), события `activity_log` (kind `event`, последние 50). Рёбра только из реальных данных: project→tool `requires` (стек проекта ↔ детектированные инструменты), app→process `runs` (совпадение exe-пути), process→project `in` (exe внутри каталога проекта), event→app `launch` (парсинг «launch <программа>»). Нет соответствия → узел изолирован (никаких выдуманных рёбер). Источники защитчены try/except (недоступный источник → просто нет узлов). `stats` дополнены `by_kind`/`relations`.
- **Страница**: цвет узлов по kind (tool зелёный / process оранжевый / event фиолетовый / знания синий), стиль рёбер по relation (link/requires/runs сплошные, tag/in/launch пунктир), статус со счётчиками по kind, фильтр kind (фокус визуала), related-поиск включает рантайм-узлы. Страница запрашивает `include_runtime=True`.
- Верификация: entity_graph service 14 + page 11 тестов зелёные (runtime-логика с инъекцией tools/procs; рендер страницы с фиксированным графом — детерминированно, без медленного detect_all).

### Исправления (закрытие деферред-миноров, batch 3 — 2026-12-20)

- **Роутер** (`control.py::_best_module`): prefix-матч отклоняется, если остаток токена — кириллица («граф» не хватает «график»); цифровые суффиксы («python3») и частичный ввод аливы («сущн»→«сущности») сохранены.
- **Chart** (`chart.py::set_series`): ось X — относительные секунды (t - t0) вместо нормализации в [t0, t0+1] (выглядела как epoch).
- **AppContext**: `self.memory` (KnowledgeStore) + `self.fileindex` (FileIndexer) — доступны из любого модуля через ctx.
- **network_intel**: `collect()` — один проход net_connections + один net_io_counters (было 3+2); страница System Monitor использует его; честные счётчики («показаны 200 из N» при превышении кэпа таблицы).
- **automation** (`service.py`): PermissionGate покрывает open_folder/open_project/open_vscode/open_terminal (EXECUTE_APPLICATION) + run_backup_profile (WRITE_FILES) — аудит-лог в worker-потоке; notify/check_system без гейта (безвредные).
- **Экспорт базы знаний** (`nexus_memory_page.py::export_ui`): export_json + запись файла вне GUI-потока (run_async, key=export) — GUI не виснет на больших базах.
- Верификация: 135 тестов зелёные блоками (изменённые области + потребители AppContext + GUI-страницы + smoke-навигация, NEX-10), EXE пересобран + жив запуск.

### Изменения (финальная полировка Release 3.0 — закрытие деферред-миноров)

- **Закрыты деферред-миноры инкрементов 1–8** (TDD, tests/test_cleanup_fixes.py): palette — одиночный клик не выполняет; base.run_async — сброс busy при исключении submit; router — мёртвая ветка «открой приложение» убрана, «запусти …» с fuzzy-fallback + nlower-поиск AppStore.list (кириллица), алиас «сеть»; MODULE_KEYWORDS для nexus_memory/storage_intelligence/developer_center; boot_analyzer — сегментный анализ подозрительных путей (C:\Windows\Temp→suspicious, «\template» не ложное срабатывание); resource_planner — GGUF cap глубины/размера (реальные tokenizer-массивы Llama/Qwen/Gemma), «всего VRAM»; dependency_intelligence — version_arg per exe + warning-фильтр; database — Unicode nlower() для кириллического регистронезависимого поиска (nexus_memory items/search_files, AppStore.list); nexus_memory — очистка осиротевших тегов, атомарный link() с валидацией, теги через GROUP_CONCAT (N+1), сортировка тегов; developer_center — titles вместо id, удалён мёртвый _projects_cache; detect_msvc — различение таймаут/spawn/пусто/isdir + BOM.
- **Финальный ревью-прогон** всех инкрементов: cleanup-дифф отревьюен свежим ревьюером (0 Critical, 2 Important + 5 Minor — все исправлены).
- Верификация: все 43 test-файла зелёные при разбивке на блоки (NEX-10 — whole-file/whole-suite прогон флаки-висит при накоплении GUI-состояния; каждый файл/группа зелёные изолированно).

### Добавления (РАСШИРЕННЫЕ ПЛАГИНЫ, инкремент 8)

- **Расширенные плагины** (спека 2.0 §19 Plugin Manager + решение пользователя 2026-12-20): плагины теперь предоставляют **команды**, **источники данных** и **виджеты**. `PluginContext.register_command(command_id, title, handler, permission=None)` / `register_data_source(name, fn)` / `register_widget(name, fn)`; метаданные — в БД (миграция 7: `plugin_commands`, `plugin_providers`, каскады), хендлеры — in-memory активного плагина.
- **Гейтинг**: `PluginManager.run_command/read_provider` исполняют только если плагин активен (загружен) И разрешение команды выдано (default-deny, поверх существующего гейта EXECUTE_PLUGIN); ошибки хендлеров ловятся и логируются честно; деактивация очищает in-memory команды/провайдеры.
- **Интеграции**: NEXUS CONTROL router — команда активного плагина по title (fallback после встроенных команд, action ("plugin_command", "pid:cid")); `run_search_action` ветка plugin_command (статус «Плагин X: результат/ошибка»); Command Palette — команды активных плагинов (категория «Плагин») через единую точку исполнения.
- **Страница Plugin Manager**: секция «Предоставляет» — команды/данные/виджеты выбранного плагина, «Выполнить/Показать» с честным выводом (виджет — строки label:value, данные — json/str); метаданные команд видны даже когда плагин неактивен, но запуск заблокирован.
- **Тест-фикс (существовавшая флаки-тесты, не регресс)**: `wait_for_sample` в smoke_test — детерминированное ожидание первого замера монитора (ранее фиксированный pump(6) не успевал за первым тиком с GPU/процессами/дисками).

### Изменено

- requirements.txt: +pyqtgraph>=0.13, +pytest-qt>=4.2.
- Запуск приложений из поиска/палитры проходит через PermissionGate (EXECUTE_APPLICATION, запись в журнал); «найди <запрос>» из палитры показывает результаты глобального поиска; матчинг «открой <раздел>» переведён на токен-скоринг (фразы не перехватываются короткими алиасами); устаревшие ответы истории графика отбрасываются, пропущенные перезапросы выполняются.


## 2.0.0-dev — 2026-12-20

### Добавления

- Спецификация Release 2.0 сохранена: `FINAL MASTER DEVELOPMENT PROMPT 2.0.md`.
- STAGE 1 (ядро 2.0): `core/migrations.py` — миграция 3 (hardware_devices, backup_profiles, backup_history, automation_profiles, automation_actions, plugins, plugin_permissions); `core/scheduler.py` — персистентный планировщик задач через WorkerPool; `core/service_manager.py` — реестр сервисов с жизненным циклом; `core/plugin_manager.py` — реальная система плагинов (discovery→validation→registration→activation, default-deny разрешения); `core/permissions.py` — PermissionGate (10 категорий, журналирование); фасады адаптеров cpu/memory/storage/network/ai_engines; интеграция в AppContext (services.start_all при запуске, stop_all при завершении).

- STAGE 11 (MODULE 10 — HARDWARE CENTER): `adapters/hardware/queries.py` — реальные источники (реестр BIOS/платы, ctypes EnumDisplayDevices, PowerShell Get-CimInstance с 10-минутным кешем, pycaw); `modules/hardware_center` — snapshot + аудит-хранилище hardware_devices; страница с карточками, таблицами и историей снимков; тесты `tests/test_hardware.py`.

- STAGE 12 (MODULE 11 — BACKUP CENTER): `modules/backup_center/service.py` — профили (sources/dest/расписание), ZIP-архивация с исключением .venv/__pycache__/*.tmp, testzip + sha256, восстановление с запретом перезаписи без подтверждения и защитой от path traversal, планирование через core.scheduler (сервис "backup" в AppContext); страница Backup Center (профили, копия сейчас, восстановление, история); тесты `tests/test_backup.py`.

- STAGE 13 (MODULE 12 — AUTOMATION CENTER): `modules/automation_center/service.py` — сценарии из белого списка действий (запуск программы, открытие папки/проекта/VS Code/терминала, запуск бэкап-профиля, уведомление, проверка нагрузки), движок с журналированием каждого шага, триггеры manual/interval/daily/login; конструктор сценариев на странице; тесты `tests/test_automation.py`.

- STAGE 14 (MODULE 14 — PLUGIN MANAGER): страница управления плагинами: сканирование каталога data/plugins, активация через подтверждение EXECUTE_PLUGIN, диалог выдачи/отзыва прав; UI-тест полного цикла.
- STAGE 15 (FINAL INTEGRATION): глобальный поиск `core/search.py` + popup с клавиатурной навигацией (разделы, программы с запуском, проекты, AI-инструменты/модели, закладки, настройки); трей-меню по §22 (состояние, мониторинг, AI Center, настройки, быстрые действия из недавних программ, выход); пользовательский порядок разделов навигации с редактором в настройках; статус-бар: версия 2.0.0-dev, сервисы, схема БД; close_to_tray по умолчанию включён (§22).

- STAGE 16 (RELEASE): документация 06_database/07_testing/08_known_issues/09_development + README 2.0; полный прогон тестов 89 passed / 1 skipped; EXE dist/NEXUS_DESK/NEXUS_DESK.exe собран и проверен живым запуском (БД и каталоги данных создаются); релизный комплект `NEXUS_DESK_RELEASE/` (source ZIP 165 файлов — целостность OK, portable, документация, NEXUS_DESK_BACKUP, RELEASE_NOTES.md).

### Исправления

- NEX-1: платформозависимый тест детекции AI-инструментов падал на Windows (unix-фейк не исполнялся) — теперь `.bat`-фейк и `os.pathsep`. Детектор не менялся.
- (1.0 → GitHub sync) Локальная копия обновлена до актуальной версии репозитория: фикс стрелок QSpinBox и индикаторов QCheckBox в теме, добавлены иконки arrow_up/down (dark/light).

### Изменения

- Зафиксированы технические решения 2.0: графики — собственный компонент (pyqtgraph не добавляется), Windows API — ctypes (pywin32 не добавляется), WMI/CIM через PowerShell как дополнительный источник данных оборудования.

- Исправление NEX-2: разрешение .lnk в целевой .exe (один батч WScript.Shell COM), дедупликация по реальному пути исполняемого файла, identifier-aware дедупликация (одинаковое имя ≠ одна программа).
- Исправление NEX-3: UWP-запуск — from_uwp строит полный AUMID, AppStore.launch открывает `shell:AppsFolder\<AUMID>`; UWP-запуски попадают в историю.
- Исправление NEX-4: в Digital Analytics период «Пользовательский» с выбором дат (календарь), диапазон идёт в `period_range("custom", ...)`.
- Исправление NEX-5: перетаскивание виджетов (drag&drop) в диалоге настройки Command Center + кнопки ↓↑.
- Частичное исправление NEX-6: предиктор отказа SMART через root\wmi MSStorageDriver_FailurePredictStatus; при недоступности — честный UNKNOWN в Hardware Center.

### Известные проблемы

- NEX-1 исправлен; NEX-2…NEX-6 открыты — см. `KNOWN_ISSUES.md`.
