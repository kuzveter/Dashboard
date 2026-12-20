# Release 3.0 Increment 1 Implementation Plan (PyQtGraph + Async on_show + Command Palette + NEXUS CONTROL v1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Начать Release 3.0 (спека FINAL MASTER DEVELOPMENT PROMPT 3.0): мигрировать графики на pyqtgraph, убрать блокировку GUI-потока при первом показе тяжёлых страниц, добавить Command Palette (Ctrl+K) и NEXUS CONTROL v1 (локальный Command Router с allowlist).

**Architecture:** `LineChart` сохраняет публичный API (`set_series`, `fixed_max`, `unit`), внутренности переписаны на pyqtgraph `PlotWidget`. Асинхронность — через существующий `ctx.workers` (`WorkerPool.submit`, колбэки уже доставляются в GUI-поток). Командная инфраструктура: `core/commands.py` (реестр команд) + `core/control.py` (NEXUS CONTROL роутер, allowlist, без subprocess/LLM) + `ui/components/command_palette.py` (QDialog, Ctrl+K), история в новой таблице `command_history` (миграция БД 2→3).

**Tech Stack:** Python 3.12, PySide6, pyqtgraph 0.14.0, SQLite, pytest (QT_QPA_PLATFORM=offscreen в tests/conftest.py), PyInstaller onedir.

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` (§5.18 NEXUS CONTROL, §6.8 Command Palette, §19 правила, §11 производительность). Решение пользователя от 2026-12-20: мигрировать графики на pyqtgraph (отменяет прежнее решение «pyqtgraph НЕ добавлять»); Windows API остаётся на ctypes (pywin32 НЕ добавлять).

## Global Constraints

- Windows API — только ctypes; pywin32 не добавлять (решение пользователя 2026-12-20 сохранено).
- Никаких сетевых запросов в новых модулях; NEXUS CONTROL — только локальный Command Router без LLM (спека §6.18).
- Запрещено выполнять произвольный текст через subprocess/PowerShell/CMD (спека §6.18): роутер — только allowlist-шаблоны с заранее определёнными обработчиками.
- Опасные действия (запуск приложений) — через `ctx.permissions.request("EXECUTE_APPLICATION", …)` с записью в activity_log.
- GUI-поток не блокировать (спека §19.16): длительные вызовы — только через `ctx.workers`.
- Статусы честности: DONE/PARTIAL/FAILED/UNKNOWN/UNAVAILABLE/DISABLED (спека §1.3); не выдавать оценки за факты.
- Тесты: `.venv/Scripts/python.exe -m pytest -q`, offscreen; полный прогон ~4.5 мин, все 99+ тестов зелёные после каждого Task.
- БД: миграции только в `core/migrations.py` через список MIGRATIONS, параметризованные запросы.

## Review Focus

- pyqtgraph под `QT_QPA_PLATFORM=offscreen`: рендер/легенда не должны падать в тестах → тест рендера в Task 1.
- Повторный `on_show` не должен накапливать фоновые задачи пула (лимит 4 потока) → guard «один незавершённый запрос на секцию» в Task 2.
- Роутер на произвольный текст («удали всё», «format c:') обязан вернуть UNKNOWN и ничего не выполнить → тест в Task 6.
- Роутер на запуск приложения обязан идти через PermissionGate и писать в журнал → тест в Task 6.
- Смена темы не должна оставлять чёрный фон графиков (pyqtgraph default background) → тест/проверка в Task 1.

---

### Task 1: Миграция LineChart на pyqtgraph

**Files:**
- Modify: `requirements.txt` (добавить `pyqtgraph>=0.13`)
- Modify: `src/nexus/ui/components/chart.py` (полностью, сохранив API)
- Test: `tests/test_chart_pyqtgraph.py` (новый)

**Interfaces:**
- Consumes: ничего нового.
- Produces: `PALETTE: list[str]` (6 цветов, как сейчас), `class LineChart(QWidget)` с `__init__(self, fixed_max: float | None = None, unit: str = "")`, атрибут `self.series: dict[str, list[tuple[float, float]]]`, метод `set_series(self, series: dict) -> None`. Все вызывающие (`analytics_page.py:34`, `system_monitor_page.py:96`) НЕ меняются.

- [ ] **Step 1: Write the failing test**

```python
def test_linechart_renders_series_offscreen(qtbot):
    from nexus.ui.components.chart import LineChart
    c = LineChart(unit="%")
    c.set_series({"CPU": [(0, 10), (1, 20), (2, 15)], "RAM": [(0, 30), (1, 35), (2, 40)]})
    assert len(c._plot_items) == 2          # внутренний счётчик PlotDataItem
    assert c.series["CPU"][1] == (1, 20)

def test_linechart_empty_series_shows_message(qtbot):
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    c.set_series({})
    assert c._empty_label.isVisibleTo(c)    # «нет данных» вместо пустого графика

def test_linechart_transparent_background():
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    assert c._plot_box.backgroundBrush().style() == Qt.BrushStyle.NoBrush  # тема красит фон
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/Scripts/python.exe -m pytest tests/test_chart_pyqtgraph.py -v`
Expected: FAIL — `_plot_items`/`_empty_label`/`_plot_box` не существуют (или AttributeError на старой реализации).

- [ ] **Step 3: Rewrite `src/nexus/ui/components/chart.py` on pyqtgraph**

Реализация: контейнер QWidget с QVBoxLayout; при пустом series — QLabel «нет данных», при данных — `pyqtgraph.PlotWidget` (background=None → прозрачный), по одному `PlotDataItem` на серию с `pen=pg.mkPen(QColor(PALETTE[i]), width=2)`, `setDownsampling(auto=True)`, `setClipToView(True)`; легенда внизу (`legend = pw.addLegend(offset=(8,2))` под осью), Y-подписи с `unit`, `fixed_max` задаёт `setYRange(0, fixed_max*1.1)`; хранить `self._plot_items: list`, `self._empty_label`, `self._plot_box = pw.plotItem`. `set_series` пересоздаёт items. pyqtgraph устанавливать НЕ здесь — уже в venv (0.14.0), в requirements.txt и в `dashboard.spec` ничего не нужно (PyInstaller найдёт через импорт).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/Scripts/python.exe -m pytest tests/test_chart_pyqtgraph.py -v`
Expected: PASS (3 теста).

- [ ] **Step 5: Полный прогон + коммит**

Run: `.venv/Scripts/python.exe -m pytest -q` → Expected: все зелёные (99+ новых), analytics/system_monitor страницы с графиками не сломались.
```bash
cd "G:/Project/Dashboard_2" && git add -A && git commit -m "feat: migrate LineChart to pyqtgraph 0.14 (public API unchanged)"
```

### Task 2: Асинхронный on_show для Windows Control

**Files:**
- Modify: `src/nexus/ui/pages/base.py` (добавить метод `run_async`)
- Modify: `src/nexus/ui/pages/windows_control_page.py` (on_show + load_* на async)
- Test: `tests/test_async_pages.py` (новый)

**Interfaces:**
- Consumes: `ctx.workers.submit(fn, on_result, on_error)` (WorkerPool, колбэк в GUI-потоке).
- Produces: `BasePage.run_async(self, ctx, fn, on_result, on_error=None) -> None` — оборачивает колбэки в try/лог, ведёт `self._pending: dict[str, bool]` по ключу секции; метод `BasePage._section_busy(key: str) -> bool`. Сигнатура обработчиков страниц не меняется (done(rows) и т.п.).

- [ ] **Step 1: Write the failing test**

```python
def test_run_async_delivers_result(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    got = []
    page.run_async(mini_ctx, lambda: [1, 2], lambda rows: got.append(rows), key="net")
    qtbot.waitUntil(lambda: got == [[1, 2]], timeout=3000)
    assert not page._section_busy("net")

def test_run_async_skips_when_section_busy(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    calls = []
    gate = threading.Event()
    page.run_async(mini_ctx, lambda: gate.wait(2), lambda r: calls.append(r), key="svc")
    page.run_async(mini_ctx, lambda: "second", lambda r: calls.append(r), key="svc")  # пропустится
    gate.set()
    qtbot.waitUntil(lambda: len(calls) == 1, timeout=3000)

def test_run_async_reports_error(qtbot, mini_ctx):
    page = WindowsControlPage(mini_ctx)
    errs = []
    page.run_async(mini_ctx, lambda: 1/0, lambda r: None, on_error=lambda e: errs.append(e), key="x")
    qtbot.waitUntil(lambda: bool(errs), timeout=3000)
```

(fixture `mini_ctx` — лёгкий AppContext с tmp_path, уже есть паттерн в smoke-тестах.)

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/Scripts/python.exe -m pytest tests/test_async_pages.py -v`
Expected: FAIL — `run_async` не существует.

- [ ] **Step 3: Implement run_async в base.py + перевести windows_control_page**

`run_async` ставит `self._pending[key]=True`, вызывает `ctx.workers.submit`; в on_result/on_error сбрасывает флаг и вызывает пользовательский колбэк. В windows_control_page: `on_show()` вызывает `self.run_async(ctx, fn, done, key=...)` для net/startup/services/audio/components; каждый `load_*` переносит тело в функцию без GUI-доступа, `done` заполняет таблицы. На время загрузки — placeholder-текст «Загрузка…» в существующих виджетах (честный статус, не выдуманные данные).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/Scripts/python.exe -m pytest tests/test_async_pages.py -v` → PASS.

- [ ] **Step 5: Полный прогон + коммит**

Run: `.venv/Scripts/python.exe -m pytest -q` → все зелёные.
```bash
git add -A && git commit -m "feat: async on_show for Windows Control via WorkerPool (no GUI-thread blocking)"
```

### Task 3: Асинхронный refresh_processes в System Monitor

**Files:**
- Modify: `src/nexus/ui/pages/system_monitor_page.py` (`refresh_processes`, `on_show`)
- Test: `tests/test_async_pages.py` (дополнить)

**Interfaces:**
- Consumes: `BasePage.run_async(ctx, fn, on_result, on_error, key=...)` из Task 2.
- Produces: без нового API; `refresh_processes()` становится async (key="processes"), таблица процессов заполняется в колбэке.

- [ ] **Step 1: Write the failing test**

```python
def test_refresh_processes_is_async(qtbot, mini_ctx, monkeypatch):
    page = SystemMonitorPage(mini_ctx)
    monkeypatch.setattr("nexus.core.sysinfo.top_processes", lambda *a, **k: [{"pid": 1, "name": "x", "cpu": 1.0, "ram": 2.0}])
    page.refresh_processes()
    assert page._section_busy("processes")          # задача ушла в пул, не в GUI-поток
    qtbot.waitUntil(lambda: page.proc_t.rowCount() == 1, timeout=3000)
```

(имя функции-источника проверить по факту в `refresh_processes` и подставить реальное.)

- [ ] **Step 2: Run to verify FAIL** — `refresh_processes` синхронный, `_section_busy` после возврата False.
- [ ] **Step 3: Implement** — перенести перебор процессов в worker, `on_show` больше не ждёт; guard от двойного запуска.
- [ ] **Step 4: Run to verify PASS** + полный прогон `-q` зелёный.
- [ ] **Step 5: Commit** — `git commit -m "feat: async process list in System Monitor on_show"`.

### Task 4: Миграция БД 3 (command_history) + CommandRegistry

**Files:**
- Modify: `src/nexus/core/migrations.py` (миграция (3, """CREATE TABLE command_history …""") + миграция данных не нужна)
- Create: `src/nexus/core/commands.py`
- Test: `tests/test_command_registry.py` (новый)

**Interfaces:**
- Consumes: `db.query/execute` существующего Database API (проверить точные имена по database.py).
- Produces:
  - таблица `command_history(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, source TEXT NOT NULL, command TEXT NOT NULL, status TEXT NOT NULL, detail TEXT DEFAULT '')`;
  - `@dataclass Command: id: str, title: str, category: str, handler: Callable[[AppContext, MainWindow], tuple]` — handler возвращает action-кортеж формата `("page", module_id)` / `("launch_app", id)` / `("open_path", path)` / `("theme_toggle", "")` для единообразия с `run_search_action`;
  - `class CommandRegistry: register(id, title, category, handler) -> None; all() -> list[Command]; get(id) -> Command | None`;
  - `def build_default_registry(ctx, window) -> CommandRegistry` — 14 команд «Открыть <раздел>» (все module_id из reg.MODULES, кроме settings-специальных — тоже открыть), плюс `theme_toggle`, `show_notifications`;
  - `def log_command(ctx, source: str, command: str, status: str, detail: str = "") -> None` — пишет в command_history; SCHEMA_VERSION станет 3.

- [ ] **Step 1: Write the failing test**

```python
def test_migration_3_creates_command_history(mini_ctx):
    assert mini_ctx.db.version() == 3
    mini_ctx.db.execute("INSERT INTO command_history(ts, source, command, status) VALUES (?, ?, ?, ?)",
                        ("2026-12-20T10:00:00", "palette", "open:system_monitor", "DONE"))
    assert mini_ctx.db.query("SELECT command FROM command_history").fetchall()

def test_default_registry_lists_all_pages(mini_ctx, qtbot_factory):
    r = build_default_registry(mini_ctx, None)
    ids = [c.id for c in r.all()]
    assert "open:system_monitor" in ids and "open:command_center" in ids
    assert len(ids) >= 14

def test_registry_run_returns_action(mini_ctx):
    r = build_default_registry(mini_ctx, None)
    assert r.get("open:system_monitor").handler(mini_ctx, None) == ("page", "system_monitor")
    assert r.get("theme_toggle").handler(mini_ctx, None) == ("theme_toggle", "")
```

- [ ] **Step 2: Run to verify FAIL** (версия БД 2, модуля commands нет).
- [ ] **Step 3: Implement** миграцию 3 и `core/commands.py` (точные имена query/execute взять из `core/database.py`; existing migrations как шаблон).
- [ ] **Step 4: Run to verify PASS** + полный прогон (все smoke-тесты должны пережить v3).
- [ ] **Step 5: Commit** — `git commit -m "feat: DB migration 3 command_history + CommandRegistry with default page commands"`.

### Task 5: Command Palette UI (Ctrl+K)

**Files:**
- Create: `src/nexus/ui/components/command_palette.py`
- Modify: `src/nexus/ui/main_window.py` (импорт, `QShortcut("Ctrl+K")`, exec)
- Test: `tests/test_command_palette.py` (новый)

**Interfaces:**
- Consumes: `CommandRegistry.all()`, `log_command(ctx, ...)`, `MainWindow.run_search_action(res: dict)` (уже есть, action-кортежи совместимы).
- Produces: `class CommandPalette(QDialog)`:
  - `__init__(self, window: MainWindow, ctx, registry: CommandRegistry)`;
  - `open_(self)` — показать поверх, очистить ввод, заполнить список всеми командами;
  - ввод фильтрует по подстроке в title/category; Enter — выполнить выбранную; Esc — закрыть;
  - выполнение: `status = "DONE"`, `log_command(ctx, "palette", cmd.id, status)`, затем `window.run_search_action({"action": cmd.handler(ctx, window)})`; для `("theme_toggle", "")` — вызов `window.apply_theme()` с переключением `config["theme"]` dark↔light.

- [ ] **Step 1: Write the failing test**

```python
def test_palette_lists_and_filters(mini_ctx, qtbot):
    w = MainWindow(mini_ctx)          # паттерн из smoke_test
    p = CommandPalette(w, mini_ctx, build_default_registry(mini_ctx, w))
    p.open_(); p.filter_input.setText("монитор")
    assert p.matches_count() >= 1

def test_palette_executes_page_command(mini_ctx, qtbot):
    w = MainWindow(mini_ctx)
    p = CommandPalette(w, mini_ctx, build_default_registry(mini_ctx, w))
    p.open_(); p.execute_current()
    assert w.stack.currentWidget() is w.pages["command_center"] or w.current_page == "command_center"
    row = mini_ctx.db.query("SELECT status FROM command_history WHERE source='palette'").fetchone()
    assert row and row[0] == "DONE"
```

- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** palette + wiring Ctrl+K в MainWindow (`QShortcut(QKeySequence("Ctrl+K"), self, activated=palette.open_)`); палитра тематизируется автоматически через QSS `QDialog` (NEX-8).
- [ ] **Step 4: Run to verify PASS** + полный прогон.
- [ ] **Step 5: Commit** — `git commit -m "feat: Command Palette (Ctrl+K) over CommandRegistry, history in command_history"`.

### Task 6: NEXUS CONTROL v1 — CommandRouter (allowlist)

**Files:**
- Create: `src/nexus/core/control.py`
- Test: `tests/test_command_router.py` (новый)

**Interfaces:**
- Consumes: `global_search(ctx, q)`, `ctx.apps.list(search=…)`/`ctx.apps.launch(id)`, `ctx.permissions.request("EXECUTE_APPLICATION", desc, confirm=None)`, `log_command` из Task 4, `ctx.monitor.latest` (последний сэмпл CPU/RAM), MODULES.
- Produces: `class CommandRouter: __init__(self, ctx, window); route(self, text: str, confirm=None) -> dict` — возвращает `{"status": "DONE"|"UNKNOWN"|"UNAVAILABLE", "text": str, "action": tuple|None}`:
  - «открой <название раздела>» / «open <page>» → `("page", module_id)`;
  - «покажи загрузку (cpu|ram|gpu|диска|сети|памяти)» → текст из `ctx.monitor.latest` (если latest None → status UNAVAILABLE);
  - «запусти <приложение>» → поиск в `ctx.apps.list`, подтверждение `ctx.permissions.request("EXECUTE_APPLICATION", f"Запуск {name}")` (confirm=None в тестах/фоне разрешает и логирует), action `("launch_app", id)`;
  - «найди <q>» → результаты `global_search`, action `("search", q)` (палитра покажет список);
  - «ошибки за сегодня» → счётчик из журнала БД;
  - всё остальное → `{"status": "UNKNOWN", "text": "Команда не распознана. NEXUS CONTROL работает только по allowlist.", "action": None}` — БЕЗ выполнения чего-либо.

- [ ] **Step 1: Write the failing test**

```python
def test_router_opens_page(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("открой мониторинг")
    assert r["status"] == "DONE" and r["action"] == ("page", "system_monitor")

def test_router_cpu_report(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("покажи загрузку CPU")
    assert r["status"] == "DONE" and "CPU" in r["text"]

def test_router_launch_goes_through_gate(mini_ctx):
    launched = []
    mini_ctx.apps.launch = lambda aid: launched.append(aid)
    mini_ctx.apps.list = lambda search="": [{"id": "a1", "name": "Notepad++", "path": ""}]
    r = CommandRouter(mini_ctx, None).route("запусти notepad")
    assert r["action"] == ("launch_app", "a1") and launched == []
    # запуск произойдёт только при execute_action на палитре; route только возвращает action

def test_router_unknown_text_is_never_executed(mini_ctx):
    r = CommandRouter(mini_ctx, None).route("format c: и удали всё")
    assert r["status"] == "UNKNOWN" and r["action"] is None

def test_router_logs_to_history(mini_ctx):
    CommandRouter(mini_ctx, None).route("открой настройки")
    assert mini_ctx.db.query("SELECT status FROM command_history WHERE source='nexus_control'").fetchone()
```

(Ставка на action-кортеж вместо прямого запуска: единая точка выполнения = `run_search_action`, там уже есть обработка ошибок.)

- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** `core/control.py` — матчинг по нормализованному тексту (lower, ё→е), шаблоны-функции; в route НИКАКИХ side-effect запусков, только формирование action + запись в command_history.
- [ ] **Step 4: Run to verify PASS** + полный прогон.
- [ ] **Step 5: Commit** — `git commit -m "feat: NEXUS CONTROL v1 — allowlist CommandRouter, no subprocess, honest UNKNOWN"`.

### Task 7: Интеграция роутера в палитру + документация + релизный цикл

**Files:**
- Modify: `src/nexus/ui/components/command_palette.py` (fallback в роутер, показ результата/действия)
- Modify: `src/nexus/ui/main_window.py` (роутер как источник палитры)
- Modify: `docs/CHANGELOG.md`, `PROJECT_STATUS.md`, `KNOWN_ISSUES.md` (закрыть UX-заметку «первый показ тяжёлых страниц блокирует UI»)
- Test: `tests/test_command_palette.py` (дополнить)

**Interfaces:**
- Consumes: `CommandRouter.route(text)` из Task 6, палитра из Task 5.
- Produces: поведение палитры: если список команд пуст после фильтра и текст непустой — показывать «Выполнить: <text>» (NEXUS CONTROL); Enter вызывает `router.route(text, confirm=self.window._confirm_dangerous)`, при `status=="DONE"` и `action` — `run_search_action`; UNKNOWN — показать текст отказа в палитре.

- [ ] **Step 1: Write the failing test**

```python
def test_palette_router_fallback(mini_ctx, qtbot):
    w = MainWindow(mini_ctx)
    p = CommandPalette(w, mini_ctx, build_default_registry(mini_ctx, w))
    p.open_(); p.filter_input.setText("запусти калькулятор")
    assert p.has_router_fallback()                    # предложение «Выполнить: …»
    p.execute_current()
    row = mini_ctx.db.query("SELECT source FROM command_history ORDER BY id DESC LIMIT 1").fetchone()
    assert row[0] == "nexus_control"
```

- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** интеграцию (MainWindow создаёт один CommandRouter, палитра его использует).
- [ ] **Step 4: Run to verify PASS** + полный прогон `.venv/Scripts/python.exe -m pytest -q` → все зелёные.
- [ ] **Step 5: Документация** — CHANGELOG (Release 3.0 increment 1), PROJECT_STATUS (текущий этап Release 3.0, pyqtgraph-решение обновлено), KNOWN_ISSUES (UX-заметка закрыта async on_show), обновить memory проекта.
- [ ] **Step 6: Сборка и релиз** — `.venv/Scripts/python.exe -m PyInstaller --noconfirm --clean dashboard.spec`; robocopy portable + zip + docs; запуск EXE и живая проверка палитры/роутера.
- [ ] **Step 7: Commit + push** — `git commit -m "feat: palette↔router integration, docs, release 3.0 increment 1"`; `git push`.

---

## Self-review notes

- Спека покрыта: §6.8 Palette (Task 4–5, 7), §6.18 CONTROL v1 (Task 6), §11/§19.16 async (Task 2–3), решение пользователя pyqtgraph (Task 1). Остальное Release 3.0 (NEXUS MEMORY, расширенные плагины, связи данных) — следующий инкремент, сознательно вне плана.
- Не отмечать DONE до живой проверки EXE (Task 7 Step 6).
