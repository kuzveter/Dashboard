# PROJECT_STATUS — NEXUS DESK

Продукт: NEXUS DESK — локальный командный центр Windows (Python 3.12, PySide6, SQLite).
Спецификация: `FINAL MASTER DEVELOPMENT PROMPT 2.0.md` (Release 2.0, 15 модулей, STAGE 0–16).
Базовая реализация 1.0 (10 модулей) унаследована и дорабатывается до 2.0.

## Текущий этап

STAGE 0 — ENVIRONMENT AUDIT → **DONE** (см. `research/environment_audit.md`).
Далее: STAGE 1 — CORE FOUNDATION (расширение ядра 2.0).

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

- STAGE 1: core/migrations.py (вынос миграций), core/scheduler.py, core/plugin_manager.py, core/service_manager.py, перекомпоновка adapters/, БД-миграция 3 (hardware_devices, backup_profiles, backup_history, automation_profiles, automation_actions, plugins, plugin_permissions).
- STAGE 11: MODULE 10 — HARDWARE CENTER.
- STAGE 12: MODULE 11 — BACKUP CENTER.
- STAGE 13: MODULE 12 — AUTOMATION CENTER.
- STAGE 14: MODULE 14 — PLUGIN MANAGER (+ UI).
- STAGE 15: глобальный поиск, системный трей (расширенное меню), widget_manager, порядок разделов.
- STAGE 16: полный прогон тестов, документация (06_database, 07_testing, 08_known_issues, 09_development), EXE, релизный комплект.
- KNOWN ISSUES NEX-1: починить платформозависимый тест детекции AI-инструментов.

## Текущая архитектура

- `src/nexus/core` — контекст `AppContext` (явная передача сервисов, без глобалов), БД SQLite с версионируемыми миграциями и WAL, WorkerPool (ограниченный QThreadPool, колбэки только в GUI-потоке), EventBus, реестр модулей `ModuleInfo(implemented)`.
- `src/nexus/modules/<id>` — каждый модуль: сервис/хранилище + страница в `ui/pages/`. Отказ одного модуля не ломает остальные (per-page try/except в MainWindow).
- `src/nexus/adapters` — системные источники (system, gpu, windows, platform_utils).
- Данные: `%LOCALAPPDATA%\NexusDesk` (config.json, nexus.db, logs, backups, cache) — вне каталога установки.
- UI: темы GRAPHITE/MIDNIGHT/LIGHT + акценты, навигация с сворачиванием, tray при доступности.

## Последний успешный тест

2026-12-20: `pytest` — 55 passed, 1 failed (NEX-1, платформозависимый тест на Windows), 1 skipped, 63 с. Цель — полный зелёный прогон после STAGE 1.

## Текущие ограничения

См. `KNOWN_ISSUES.md` и `docs/08_known_issues.md` (после перенумерации).
