# PROJECT_STATUS — NEXUS DESK

Продукт: NEXUS DESK — локальный командный центр Windows (Python 3.12, PySide6, SQLite).
Спецификация: `FINAL MASTER DEVELOPMENT PROMPT 2.0.md` (Release 2.0, 15 модулей, STAGE 0–16).
Базовая реализация 1.0 (10 модулей) унаследована и дорабатывается до 2.0.

## Текущий этап

STAGE 15 — FINAL INTEGRATION → **DONE** (глобальный поиск по всем хранилищам с popup и клавиатурной
навигацией, расширенное меню трея по §22, пользовательский порядок разделов + настройки, статус-бар
с версией/сервисами/БД, close_to_tray по умолчанию). Следующий: STAGE 16 — RELEASE.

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

2026-12-20: полный прогон `pytest` после STAGE 1 и исправления NEX-1 — целевые файлы 19 passed
(ядро) + 10 passed (stage5_9); полный suite на момент STAGE 1: 66 passed, 1 failed (NEX-1, исправлен), 1 skipped.
Цель STAGE 16 — полный зелёный прогон.

## Текущие ограничения

См. `KNOWN_ISSUES.md` и `docs/08_known_issues.md` (после перенумерации).
