# Deferred Minors Closeout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the six deferred Release-3.0 minor items (router alias, chart x-axis, AppContext stores, network_intel walk/counts, automation permission gating, export async) with TDD, then rebuild and verify the EXE.

**Architecture:** Six independent small fixes across core/adapters/ui/modules, each pinned by its own test. No schema migration; read-only/honesty principles preserved. Verification in small blocks (NEX-10 whole-suite hang), then PyInstaller rebuild + live EXE smoke.

**Tech Stack:** Python 3.12, PySide6, pytest/pytest-qt, psutil, pyqtgraph, PyInstaller.

**Spec:** Deferred-minors ledger in `PROJECT_STATUS.md` / project memory (`nexus-desk-dashboard2`); each item's ruling is restated per task below.

## Global Constraints

- Python 3.12, PySide6; Windows API via ctypes only (never add pywin32).
- Read-only / honesty: no invented data; unknown → UNAVAILABLE/UNKNOWN with a reason.
- No DB migration (SCHEMA_VERSION stays 7).
- GUI never blocks: heavy work via `BasePage.run_async(ctx, fn, on_result, on_error, key)`.
- Tests run in small blocks (5–9 files); kill zombie `python.exe` before runs (NEX-10).
- Test command: `.venv/Scripts/python.exe -m pytest <files> -q` from `G:/Project/Dashboard_2`.
- User-facing failure/blocked reports in English; code/identifiers/paths unchanged.

## Review Focus

- «открой график…» must NOT open Entity Graph, while «открой граф» / «граф сущностей» still must (word-boundary regression risk) → pinned in Task 1.
- Chart x-axis must read as elapsed seconds, not epoch-like `[t0, t0+1]`; line shape unchanged → Task 1.
- network_intel summary count must be honest and consistent with the table cap; a single `net_connections` walk per refresh → Task 2.
- Automation launch/execute/write actions must be audit-logged through PermissionGate; harmless notify/check_system stay ungated → Task 3.
- Knowledge-base export must not freeze the GUI on large bases; completion still reported → Task 4.
- `ctx.memory` / `ctx.fileindex` available without circular imports or heavy init → Task 1.

---

### Task 1: Core minors — router word-boundary, chart x-axis, AppContext stores

**Files:**
- Modify: `src/nexus/core/control.py` (`_best_module`, ~lines 134–157)
- Modify: `src/nexus/ui/components/chart.py` (`set_series`, ~lines 43–72)
- Modify: `src/nexus/core/application.py` (`AppContext.__init__`, ~lines 39–42)
- Test: `tests/test_command_router.py`, `tests/test_chart_pyqtgraph.py`, `tests/test_core.py`

**Interfaces:**
- Consumes: existing `CommandRouter.route(q)`, `LineChart.set_series(dict)`, `AppContext`.
- Produces: `_best_module` rejects Cyrillic-remainder prefix matches; `set_series` plots relative seconds; `AppContext.memory: KnowledgeStore`, `AppContext.fileindex: FileIndexer`.

- [ ] **Step 1: Write failing router tests** in `tests/test_command_router.py`:

```python
def test_router_otkroi_grafik_not_entity_graph(app_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("открой график")["action"] != ("page", "entity_graph")
    assert r.route("открой график загрузки")["action"] != ("page", "entity_graph")

def test_router_otkroi_graf_still_entity_graph(app_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("открой граф")["action"] == ("page", "entity_graph")
```

- [ ] **Step 2: Run** `pytest tests/test_command_router.py -q` → the «открой график» test FAILS (currently routes to entity_graph).

- [ ] **Step 3: Fix `_best_module`** in `control.py`: in the `elif len(a) >= 4 and len(t) >= 4 and (t.startswith(a) or a.startswith(t))` branch, when `t.startswith(a)` and `len(t) > len(a)`, set `s = 0` if the remainder `t[len(a):]` contains any Cyrillic char (`'\u0400' <= ch <= '\u04FF'`); otherwise keep `s = len(t)`. The `a.startswith(t)` (partial-alias) direction is unchanged.

- [ ] **Step 4: Run** router tests → PASS. Write failing chart test in `tests/test_chart_pyqtgraph.py`:

```python
def test_chart_x_axis_relative_seconds(qapp):
    from nexus.ui.components.chart import LineChart
    c = LineChart()
    c.set_series({"cpu": [(100.0, 10.0), (130.0, 20.0)]})
    item = c._plot_items[0]
    xs = item.getData()[0]
    assert xs == [0.0, 30.0]   # relative seconds, not [t0, t0+1]
```

- [ ] **Step 5: Run** chart test → FAIL (currently `[100.0, 101.0]`). Fix `set_series` in `chart.py`: plot `[t - t0 for t, _ in pts]` instead of `[t0 + (t - t0) / span for t, _ in pts]`; drop the `span` normalization (keep `vmax`/y-range logic). Run → PASS. Update any existing chart test that asserted the old `[t0, t0+1]` x-values.

- [ ] **Step 6: Write failing AppContext test** in `tests/test_core.py`:

```python
def test_app_context_has_memory_and_fileindex(tmp_path):
    from nexus.core.application import AppContext
    from nexus.modules.nexus_memory.store import KnowledgeStore
    from nexus.modules.nexus_memory.indexer import FileIndexer
    ctx = AppContext(base=tmp_path)
    assert isinstance(ctx.memory, KnowledgeStore)
    assert isinstance(ctx.fileindex, FileIndexer)
```

- [ ] **Step 7: Run** → FAIL (AttributeError). Fix `AppContext.__init__` in `application.py`: import `KnowledgeStore`/`FileIndexer` and add `self.memory = KnowledgeStore(self.db)` and `self.fileindex = FileIndexer(self.db)` next to `self.apps`/`self.projects`. Run → PASS.

- [ ] **Step 8: Commit** `git add src/nexus/core/control.py src/nexus/ui/components/chart.py src/nexus/core/application.py tests/test_command_router.py tests/test_chart_pyqtgraph.py tests/test_core.py && git commit -m "fix: deferred minors — router word-boundary, chart relative-time x-axis, ctx.memory/fileindex"`

---

### Task 2: network_intel single-walk collect() + consistent counts

**Files:**
- Modify: `src/nexus/adapters/network_intel.py` (add `collect()`; keep `active_connections`/`listening_ports`/`adapter_traffic`/`summary` for compatibility)
- Modify: `src/nexus/ui/pages/system_monitor_page.py` (~lines 241–242: use `collect()` once)
- Test: `tests/test_network_intel.py`

**Interfaces:**
- Produces: `collect(conn_fn=None, proc_name_fn=None, io_fn=None) -> dict` with keys `connections: list`, `listening: list`, `traffic: list`, `summary: dict{connections:int, listening:int, adapters:int, totals:dict}`. One `conn_fn()` walk (limit 1000), one `io_fn()` walk.

- [ ] **Step 1: Write failing test** in `tests/test_network_intel.py`:

```python
def test_collect_single_walk():
    from nexus.adapters import network_intel as ni
    calls = {"n": 0}
    def conn_fn():
        calls["n"] += 1
        return [FakeConn(pid=1, type=1, laddr=("127.0.0.1", 80), raddr=("1.2.3.4", 443), status="ESTABLISHED"),
                FakeConn(pid=2, type=1, laddr=("0.0.0.0", 445), raddr=None, status="LISTEN")]
    res = ni.collect(conn_fn=conn_fn, proc_name_fn=lambda pid: "p", io_fn=lambda: {})
    assert calls["n"] == 1                       # single net_connections walk
    assert len(res["connections"]) == 2
    assert len(res["listening"]) == 1
    assert res["summary"]["connections"] == 2 and res["summary"]["listening"] == 1
```

(Use the existing fake-conn helper already present in `tests/test_network_intel.py`.)

- [ ] **Step 2: Run** → FAIL (`collect` not defined). Implement `collect()` in `network_intel.py`: one `active_connections(limit=1000, ...)` walk, derive `listening`, one `adapter_traffic(io_fn)`, build `summary` from the same walk (no re-walk). Return the dict. Run → PASS.

- [ ] **Step 3: Update `system_monitor_page.py`**: replace the 4-call lambda `(active_connections(), listening_ports(), adapter_traffic(), summary())` with a single `netintel.collect()`; fill the connections table with `res["connections"][:200]` and set the status to reflect the honest count vs cap, e.g. `f"Соединений: {res['summary']['connections']} (в таблице {min(200, len(res['connections']))})"`. Keep listening/traffic tables fed from `res`. Run the network/insights page tests → PASS (update any that asserted the old call shape).

- [ ] **Step 4: Commit** `git add src/nexus/adapters/network_intel.py src/nexus/ui/pages/system_monitor_page.py tests/test_network_intel.py && git commit -m "perf: network_intel single-walk collect() + honest connection counts"`

---

### Task 3: automation PermissionGate for launch/execute/write actions

**Files:**
- Modify: `src/nexus/modules/automation_center/service.py` (`_act_open_folder`/`_act_open_project`/`_act_open_vscode`/`_act_open_terminal`/`_act_run_backup_profile`, ~lines 113–160)
- Test: `tests/test_automation.py`

**Interfaces:**
- Consumes: `PermissionGate.request(category, description, confirm=None, source="automation")`; categories `EXECUTE_APPLICATION`, `WRITE_FILES` (both in `CATEGORIES`).
- Produces: each gated action logs `permission:<CATEGORY>` to `activity_log` before acting; returns `(False, "не подтверждено")` if a gate denies (confirm=None → always allow+log in worker context).

- [ ] **Step 1: Write failing test** in `tests/test_automation.py`: build a profile with an `open_terminal` (or `run_backup_profile`) action, run the engine, assert `activity_log` contains `permission:EXECUTE_APPLICATION` (resp. `permission:WRITE_FILES`) with `source="automation"`.

- [ ] **Step 2: Run** → FAIL (no permission log for these actions). Implement: at the start of `_act_open_folder`, `_act_open_project`, `_act_open_vscode`, `_act_open_terminal` add `gate.request("EXECUTE_APPLICATION", f"сценарий: <описание>", confirm=None, source="automation")`; in `_act_run_backup_profile` add `gate.request("WRITE_FILES", "сценарий: резервная копия профиля", confirm=None, source="automation")`. If a gate returns False, return `(False, "не подтверждено")`. Leave `_act_notify`/`_act_check_system` ungated. Run → PASS.

- [ ] **Step 3: Commit** `git add src/nexus/modules/automation_center/service.py tests/test_automation.py && git commit -m "fix: automation PermissionGate covers open/terminal/vscode/backup actions (audit log)"`

---

### Task 4: knowledge-base export off the GUI thread

**Files:**
- Modify: `src/nexus/ui/pages/nexus_memory_page.py` (`export_ui`, ~lines 261–269)
- Test: `tests/test_nexus_memory_page.py`

**Interfaces:**
- Consumes: `BasePage.run_async(ctx, fn, on_result, on_error, key)`, `KnowledgeStore.export_json()`.
- Produces: `export_ui(path=None)` performs the dialog on the GUI thread, then `export_json()` + file write in a worker; status «Экспортирую…» → «Экспортировано: <path>» (or «Экспорт: <error>»).

- [ ] **Step 1: Update the export test** in `tests/test_nexus_memory_page.py` to await async completion — after `page.export_ui(str(out))`, `qtbot.waitUntil(lambda: out.exists() and "Экспортировано" in page.index_status.text(), timeout=8000)` then assert the JSON parses and matches `store.export_json()`.

- [ ] **Step 2: Run** → FAIL (export still synchronous / status not set as expected). Rewrite `export_ui`: keep the `QFileDialog.getSaveFileName` on the GUI thread; move `self.store.export_json()` + `json.dump(...)` into a `work()` closure run via `self.run_async(self.ctx, work, on_result, on_error, key="export")`; set status in the callbacks. Run → PASS.

- [ ] **Step 3: Commit** `git add src/nexus/ui/pages/nexus_memory_page.py tests/test_nexus_memory_page.py && git commit -m "perf: knowledge-base export runs off the GUI thread (run_async)"`

---

### Task 5: Docs, verification, rebuild, release

**Files:**
- Modify: `CHANGELOG.md`, `PROJECT_STATUS.md`, `docs/04_modules.md` (mark the six deferred minors closed)
- Test: full verification in blocks; PyInstaller rebuild; live EXE smoke.

- [ ] **Step 1:** Update docs — CHANGELOG entry «Закрыты деферред-миноры (batch 3)»; PROJECT_STATUS current stage; 04_modules notes. Remove the six items from the deferred-minors ledger in project memory.

- [ ] **Step 2: Verify in blocks** (NEX-10): `test_command_router.py test_chart_pyqtgraph.py test_core.py` ; `test_network_intel.py test_insights_tabs.py` ; `test_automation.py` ; `test_nexus_memory_page.py test_nexus_memory.py` ; then a smoke group. Kill zombie python first.

- [ ] **Step 3: Rebuild** `.venv/Scripts/python.exe -m PyInstaller --noconfirm --clean dashboard.spec`; `robocopy dist\NEXUS_DESK NEXUS_DESK_RELEASE\NEXUS_DESK_PORTABLE /MIR`; launch EXE and confirm `Responding=True`.

- [ ] **Step 4: Commit** docs; attempt `git push` (expected blocked — no credentials; report in English). Update project memory.