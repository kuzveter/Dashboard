# Правила дальнейшего развития (для человека или другого ИИ-разработчика)

## Спецификация и состояние

- Спецификация: `FINAL MASTER DEVELOPMENT PROMPT 2.0.md` (старая 1.0 — `MASTER DEVELOPMENT PROMPT v1.0.md`).
- Состояние: `PROJECT_STATUS.md` (этапы, ограничения, последний тест), `KNOWN_ISSUES.md` (NEX-ID),
  `CHANGELOG.md` (история). Обновлять после каждого завершённого этапа.

## Как запускать

```
run.bat            # создание .venv, зависимости, запуск
run_debug.bat      # запуск с консольными логами
build_exe.bat      # PyInstaller onedir -> dist/NEXUS_DESK/NEXUS_DESK.exe
python -m pytest -q
```

## Правила (сверка с §32/§37 спецификации)

1. Протокол этапа: изучить код → план → реализация → целевые тесты → полный прогон → коммит →
   обновить PROJECT_STATUS/KNOWN_ISSUES/CHANGELOG/документацию.
2. Не переписывать рабочий код без технической причины; минимальные точечные изменения.
3. Никаких фиктивных данных: недоступное значение — None/UNKNOWN с объяснением источника.
4. Опасные действия — через `core.permissions.PermissionGate` (категории §25) с подтверждением в UI.
5. Тяжёлые операции — только через `ctx.workers` (GUI-поток не блокируется); периодические задачи —
   через `ctx.scheduler`; фоновые сервисы — через `ctx.services`.
6. Новые таблицы — новая миграция в `core/migrations.py` (никогда не менять старые миграции).
7. Модуль = сервис/хранилище в `modules/<id>` + страница в `ui/pages/<id>_page.py` + запись в
   `module_registry` (implemented=True только после прохождения тестов; smoke-тест требует страницу
   для каждого модуля реестра).
8. Планировщик: `scheduler.add_job(name, fn, interval_s>=5 | daily="HH:MM", persist=True)`;
   fn выполняется в worker-потоке и не должен трогать GUI.
9. Плагины: манифест `data/plugins/<id>/manifest.json`, права default-deny, активация только через
   PluginManager.activate с подтверждением.
10. Тесты не должны требовать прав администратора и не должны запускать реальные процессы/окна.

## Известные технические решения 2.0

- Графики — собственный компонент `ui/components/chart.py` (pyqtgraph не добавляется).
- Windows API — ctypes (+ PowerShell Get-CimInstance как источник данных оборудования, с кешем 10 мин).
- Глобальный поиск — только локальные хранилища, без сканирования диска.
- `application_groups` = `user_groups(scope='apps')` (см. docs/06_database.md).
