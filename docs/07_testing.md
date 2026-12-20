# Тестирование

`python -m pytest -q` (из корня проекта; offscreen Qt включается в `tests/conftest.py`).

## Покрытие (Release 2.0)

- **Ядро**: БД/миграции (схемы 1–3, FK, backup/restore, целостность), конфиг, шина событий,
  PermissionGate (10 категорий, журналирование), ServiceManager (состояния, изоляция отказов),
  Scheduler (интервалы/дневное время, персистентность, запуск через WorkerPool без GUI-потока).
- **Мониторинг**: сборщики psutil, разбор nvidia-smi CSV, процессы (защита, завершение), хранилище метрик.
- **Application Hub**: обнаружение (в т.ч. реестр через имитацию winreg), каталог, запуск.
- **Project Station**: сканер, карточки, git-интеграции.
- **AI Center**: инструменты, модели/шарды, манифесты Ollama, процессы с VRAM.
- **File Commander**: поиск с фильтрами, операции с подтверждением, закладки.
- **Hardware Center**: структура данных реестра/CIM/ctypes/pycaw, кеш CIM, снимки в БД (`test_hardware.py`).
- **Backup Center**: архивация с исключением temp/venv, testzip + sha256, восстановление (безопасность
  перезаписи, path traversal), расписание (`test_backup.py`).
- **Automation Center**: белый список действий, движок с журналированием, триггеры (`test_automation.py`).
- **Plugins**: discovery→validation→registration→activation, default-deny разрешений, выдача прав,
  UI-цикл активации (`test_plugins.py`).
- **Stage 15**: глобальный поиск по всем категориям, порядок навигации (`test_search.py`).
- **GUI (offscreen)**: сборка всех 15 страниц, навигация, мониторинг, виджеты, графики/интервалы,
  потоковый файловый поиск, темы, трей-логика, остановка потоков, изоляция сбоя страницы (`smoke_test.py`).

## Не покрыто автоматическими тестами

Реальная Windows-специфика с правами (HKLM, службы sc), питание/звук (rundll32, pycaw API),
реальный GPU вне nvidia-smi-CSV, трей в живой системе, EXE-сборка — проверяются вручную (см. 08_known_issues.md).
