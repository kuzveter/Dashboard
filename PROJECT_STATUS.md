# PROJECT_STATUS — NEXUS DESK

Продукт: NEXUS DESK — локальный командный центр Windows (Python 3.12, PySide6, SQLite).
Спецификация: `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` (Release 3.0 — Intelligence Ecosystem). Release 2.0 завершён и принят.
Базовая реализация 1.0 (10 модулей) унаследована и дорабатывается до 2.0.

## Текущий этап

**Release 3.0 ЗАВЕРШЁН (2026-12-20).** Финальная полировка: закрыты деферред-миноры инкрементов 1–8 (TDD, tests/test_cleanup_fixes.py), финальный ревью-прогон cleanup-диффа (0 Critical, 2 Important + 5 Minor — исправлены). Все 43 test-файла зелёные при разбивке на блоки (NEX-10 — whole-file прогон флаки-висит накопительно). Деферред-остатки (performance/косметика с rulings): export_json синхронно, network тройной обход, chart ось X 0..1, ctx.memory не в AppContext, алиас «node»/«nodemon», automation PermissionGate только launch_app — все задокументированы в памяти проекта.

**Release 3.0, инкремент 8 (2026-12-20): РАСШИРЕННЫЕ ПЛАГИНЫ** — плагины предоставляют команды/источники данных/виджеты (PluginContext.register_command/data_source/widget), гейтинг разрешений плагина, интеграция в NEXUS CONTROL router + палитру + run_search_action, секция «Предоставляет» на странице Plugin Manager; миграция БД 7. Верификация: все test-файлы зелёные при разбивке на блоки (NEX-10 — whole-file прогон флаки-висит); smoke-тесты монитора сделаны детерминированными (wait_for_sample). Release 3.0 функционально completo.

**Release 3.0, инкремент 7 (2026-12-20): NEXUS CONTROL v2 + расширенный реестр команд** — запрос версий инструментов и запуск рабочего окружения (автоматизации) с подтверждением; избранное (персистентное) и история команд в палитре; исправлен системный баг конвенции WorkerPool.submit (кнопки Automation/Backup). Верификация: все test-файлы зелёные при разбивке на блоки (NEX-10 — whole-file/whole-suite прогон флаки-висит).

**Release 3.0, инкремент 6 (2026-12-20): DEPENDENCY INTELLIGENCE (углубление)** — связь стек-маркеров проекта с инструментами/компиляторами, venv-детект (filesystem-only), отсутствующие компоненты, конфликты версий в PATH; вкладка «Зависимости» в Environment & Developer Center; TOOL_SPECS + go/php/docker. Верификация: все test-файлы зелёные при разбивке на блоки (полный одночный прогон флаки-висит — NEX-10).

**Release 3.0, инкремент 5 (2026-12-20): BOOT ANALYZER / NETWORK INTELLIGENCE / RESOURCE PLANNER** — три подсистемы как вкладки в существующих разделах: анализ автозагрузки и влияния на запуск (event log, честный UNKNOWN), активные соединения/порты/трафик (read-only), оценка VRAM/RAM для локальных моделей из метаданных GGUF (явные ОЦЕНКИ). Верификация: 230 тестов (две половины: 135 + 95, 1 skipped). Полный одночный прогон остаётся флаки (NEX-10).

**Release 3.0, инкремент 4 (2026-12-20): ENVIRONMENT & DEVELOPER CENTER** — детекция инструментов разработки (14 инструментов + MSVC через vswhere) с путями/версиями/статусами, анализ PATH и дубликатов, git-статус проектов, быстрый запуск терминала/IDE/папки (read-only, ничего не устанавливается). Верификация: 204 теста (две половины: 109 + 95 passed, 1 skipped) после фикс-прохода ревью (честность rc в детекции, честный error у git-статуса, path_conflicts в воркере, роутер «где» только по инструментам). Полный одночный прогон остаётся флаки (NEX-10).

**Release 3.0, инкремент 3 (2026-12-20): STORAGE INTELLIGENCE** — анализ занятого места: размеры подкаталогов, большие файлы, потенциальные дубликаты (потоковый SHA-256 по явному запросу, без удаления файлов); «растущие каталоги» — честный UNKNOWN. Полный прогон: 177 passed / 1 skipped.

**Release 3.0, инкремент 2 (2026-12-20): NEXUS MEMORY** — локальная база знаний: заметки, авто-синк приложений/проектов/AI-моделей, теги, связи, история изменений; индексация метаданных файлов по явно выбранным каталогам (содержимое не читается), отменяемый скан, экспорт JSON, очистка; интеграция с глобальным поиском, роутером и палитрой. Миграция БД 5. Полный прогон: 154 passed / 1 skipped.

**Release 3.0, инкремент 1 (2026-12-20):** миграция графиков на pyqtgraph 0.14 (решение пользователя; прежний запрет pyqtgraph отменён, pywin32 по-прежнему не добавляется — ctypes), асинхронный on_show (Windows Control и история графика System Monitor ушли из GUI-потока; UX-заметка закрыта), Command Palette (Ctrl+K) с реестром команд и журналом command_history (миграция БД 4), NEXUS CONTROL v1 — allowlist CommandRouter без subprocess/LLM. Полный прогон: 122 passed / 1 skipped. Далее по спеке 3.0: NEXUS MEMORY, Storage Intelligence, расширенный реестр команд.

Предыдущая стадия — Release 2.0 завершён (STAGE 0–16). Пост-релизный цикл 2026-12-20: исправлены NEX-2 (разрешение .lnk),
NEX-3 (запуск UWP по AUMID), NEX-4 (пользовательский период аналитики в UI), NEX-5 (drag&drop
виджетов); NEX-6 (SMART) — частично с честным UNKNOWN. Полный прогон: **99 passed / 1 skipped**.

Живая верификация 2026-12-20 (запуск приложения + проверка каждой страницы): найдены и исправлены
NEX-7 (отсутствие `import ctypes` — мониторы молча не определялись), NEX-8 (диалоги вне темы QSS —
выцветший текст), NEX-9 (шторм исключений монитора после закрытия + флапающий тест бейджа).
Все 14 разделов, глобальный поиск, запуск приложений, сканирование проектов, настройка виджетов
проверены вживую; детали в KNOWN_ISSUES.md. Следующая активность — только развитие по пожеланиям
пользователя (кандидат: асинхронные запросы on_show для тяжёлых страниц).

## Завершённые этапы (унаследовано из 1.0, проверено тестами)

| Блок | Статус |
|---|---|
| Ядро: config, database (миграции 1–2), logging, event_bus, workers (QThreadPool), permissions, module_registry | DONE |
| Command Center (сводка, quick launch) | DONE |
| System Monitor (CPU/RAM/GPU/storage/network, графики, process manager) | DONE |
| Application Hub (реестр+меню+UWP, дедупликация, категории, запуск) | DONE |
| Project Station (сканер типов проектов, карточки, git) | DONE |
| AI Command Center (детекция инструментов/моделей, workspace, монитор) | DONE |
| File Commander (навигация, поиск, закладки, инспектор) | DONE |
| Windows Control (автозагрузка, службы, питание, звук) | DONE |
| Digital Analytics (отчёты, экспорт CSV/JSON) | DONE |
| System Intelligence (правила диагностики, история) | DONE |
| Notifications (категории, подавление повторов) | DONE |
| Settings & Security (темы, приватность, автозапуск, журнал) | DONE |
| Сборка EXE (PyInstaller onedir) | DONE (проверялась на 1.0) |

## Незавершённые задачи (план 2.0)

- STAGE 11: MODULE 10 — HARDWARE CENTER.
- STAGE 12: MODULE 11 — BACKUP CENTER.
- STAGE 13: MODULE 12 — AUTOMATION CENTER.
- STAGE 14: MODULE 14 — PLUGIN MANAGER (+ UI).
- STAGE 15: глобальный поиск, системный трей (расширенное меню), widget_manager, порядок разделов.
- STAGE 16: полный прогон тестов, документация (06_database, 07_testing, 08_known_issues, 09_development), EXE, релизный комплект.

## Текущая архитектура

- `src/nexus/core` — контекст `AppContext` (явная передача сервисов, без глобалов), БД SQLite с версионируемыми миграциями и WAL, WorkerPool (ограниченный QThreadPool, колбэки только в GUI-потоке), EventBus, реестр модулей `ModuleInfo(implemented)`.
- `src/nexus/modules/<id>` — каждый модуль: сервис/хранилище + страница в `ui/pages/`. Отказ одного модуля не ломает остальные (per-page try/except в MainWindow).
- `src/nexus/adapters` — системные источники (system, gpu, windows, platform_utils).
- Данные: `%LOCALAPPDATA%\NexusDesk` (config.json, nexus.db, logs, backups, cache) — вне каталога установки.
- UI: темы GRAPHITE/MIDNIGHT/LIGHT + акценты, навигация с сворачиванием, tray при доступности.

## Последний успешный тест

2026-12-20 (пост-релизный цикл): полный прогон `pytest` — **99 passed, 1 skipped** (2 мин 46 с).
EXE: пересобирается при изменении кода (`build_exe.bat`); первая сборка проверена живым запуском.

## Текущие ограничения

См. `KNOWN_ISSUES.md` и `docs/08_known_issues.md` (после перенумерации).
