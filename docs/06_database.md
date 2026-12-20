# База данных

SQLite (WAL, foreign_keys=ON, RLock для многопоточного доступа). Миграции: `src/nexus/core/migrations.py`,
применяются `core/database.py`, версия в `PRAGMA user_version`.

## Схема 3 (Release 2.0)

| Группа | Таблицы |
|---|---|
| Настройки/журнал | settings, activity_log, schema_version=PRAGMA user_version |
| Программы | applications, application_categories, application_launches, user_groups(scope='apps') |
| Проекты | projects, project_metadata |
| AI | ai_tools, ai_models, ai_projects |
| Мониторинг | system_metrics (+ индекс metric,ts), system_events |
| Уведомления | notifications (+ dedupe_key) |
| Файлы | user_groups(scope='bookmarks'), bookmarks |
| Оборудование (2.0) | hardware_devices |
| Резервные копии (2.0) | backup_profiles, backup_history (sha256, integrity, restored) |
| Автоматизация (2.0) | automation_profiles, automation_actions (позиции, kind, params JSON) |
| Плагины (2.0) | plugins, plugin_permissions (default-deny, granted) |

## Отклонение от спецификации (документировано)

Таблица `application_groups` из §24 реализована таблицей `user_groups` (колонка `scope`:
'bookmarks' | 'apps') — переименование сломало бы миграционную историю и существующие внешние
ключи; функционально группы программ полностью работают.

## Требования спецификации — выполнение

- Foreign Keys / Indexes / Transactions — включены и используются (`execute`/`query` с RLock).
- Migrations — версионируемые, идемпотентные, применяются при каждом открытии БД.
- Integrity Checks — `Database.integrity_ok()` при старте приложения (ошибка логируется).
- Backup/Recovery — `Database.backup()` (online-копия) и `Database.restore()` (валидация архива,
  сохранение текущей БД как .before-restore); UI: Settings → резервное копирование; Backup Center
  хранит ZIP-профили отдельно от БД-копий.
- Ограничение истории метрик — `system_monitor/store.py:prune(max_days, max_rows)`, вызывается сервисом
  мониторинга; лимиты настраиваются в Settings (history_days, history_limit_mb).
- Большие бинарные файлы в SQLite не хранятся (архивы — файлы на диске, пути и чек-суммы — в БД).
- Пакетная запись метрик — батчи в store.add; WAL-режим.


## Миграция 5 — NEXUS MEMORY (2026-12-20)

knowledge_items (kind: note/app/project/ai_model/error/fix/indexed_file; ref — обратная ссылка на каталог, source: user/auto), knowledge_tags + knowledge_item_tags, knowledge_links (related, запрет self-link на уровне store), knowledge_changes (история изменений), indexed_locations (UNIQUE path, enabled, files, indexed_at), knowledge_files (UNIQUE path, метаданные: name/ext/size_bytes/mtime; FK каскад на удаление каталога). SCHEMA_VERSION=5.
