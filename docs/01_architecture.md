# Архитектура
Слои: `core` (config, database, logging, event_bus, workers, permissions, module_registry, application) → `adapters` (psutil, nvidia-smi, Windows) → `modules` (бизнес-логика без Qt, кроме `system_monitor/service.py`) → `ui` (страницы PySide6). Зависимости идут только вниз; циклических импортов нет (модули не импортируют `ui`).
- `AppContext` (core/application.py) — общий контейнер сервисов, передаётся явно.
- Тяжёлые операции: `WorkerPool.submit/stream` (QThreadPool, колбэки в GUI-потоке) и один поток `MonitorService` (корректно останавливается при выходе).
- Данные: `%LOCALAPPDATA%\NexusDesk` (config.json, nexus.db, logs, backups, cache); переопределение — переменная `NEXUS_DATA_DIR`.
- БД: SQLite, WAL, внешние ключи, миграции по `PRAGMA user_version` (сейчас схема v2).
- Сбой одной страницы при построении заменяется страницей-заглушкой «не реализован», остальное работает.
