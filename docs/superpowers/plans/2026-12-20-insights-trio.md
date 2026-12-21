# Boot Analyzer / Network Intelligence / Resource Planner Implementation Plan (Release 3.0 increment 5, spec §6.3/§6.12/§6.11)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Три интеллектуальные подсистемы Release 3.0: Boot Analyzer (анализ автозагрузки и влияния на запуск), Network Intelligence (активные соединения, порты, трафик), Resource Planner (оценка ресурсов для локальных AI-моделей). Всё — read-only/оценки, честные UNKNOWN, без выдуманных данных.

**Architecture:** Три новых адаптера/сервиса (`adapters/boot_analyzer.py`, `adapters/network_intel.py`, `modules/resource_planner/service.py`), каждая — новая вкладка в существующем разделе (спека §4): Boot Analyzer → Windows Control, Network Intelligence → System Monitor, Resource Planner → AI Center. Без миграций БД, без новых пунктов навигации.

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6.3 BOOT ANALYZER, §6.12 NETWORK INTELLIGENCE, §6.11 RESOURCE PLANNER.

## Global Constraints

- Boot Analyzer: Windows не всегда даёт точное время запуска каждого приложения — не выдумывать; влиять на автозагрузку только через существующие confirm-потоки Windows Control; источник и достоверность для каждого результата.
- Network Intelligence: без сканирования чужих устройств, без перехвата содержимого трафика, без модификации сети; только просмотр.
- Resource Planner: все расчёты — ОЦЕНКИ (явная пометка); не обещать гарантированный запуск; недостаточно данных → UNKNOWN; модель не запускается автоматически.
- GUI не блокируется: все тяжёлые операции через ctx.workers / run_async / stream.
- Честность: недоступный источник → понятное объяснение, не нулевое значение.

## Review Focus

- Boot: путь exe отсутствует/недоступен → честная пометка, не «работает»; event log недоступен (нет прав) → UNKNOWN, не пустой «успех».
- Network: psutil.net_connections без прав / процесс без имени → честный пропуск строки, не падение; большой список соединений ограничен (limit).
- Resource Planner: не-GGUF файл / отсутствующий файл / size_bytes=None → UNKNOWN с объяснением; GGUF без head_count_kv → head_count; деление на ноль при embedding_length=0.
- Вкладки не ломают существующие тесты страниц (additive).

---

### Task 1: adapters/boot_analyzer.py — анализ автозагрузки

**Files:**
- Create: `src/nexus/adapters/boot_analyzer.py`
- Test: `tests/test_boot_analyzer.py` (новый)

**Interfaces:**
- Consumes: `windows.startup_entries()` (существующий).
- Produces:
  - `analyze_startup(entries=None) -> list[dict]` — для каждой записи: {name, path, source, enabled, publisher, exe_exists: bool|None, location_class: "system"|"user"|"suspicious"|"unknown", confidence: "high"|"medium"|"low"}; exe_exists — os.path.exists после разрешения %VAR%; location_class по пути (Program Files/Windows/System32=system, AppData/Local/Temp/Downloads=suspicious, иначе user); confidence — high если exe_exists, low иначе.
  - `boot_performance(runner=None) -> dict` — попытка прочитать Microsoft-Windows-Diagnostics-Performance (события 100/101/102) через PowerShell Get-WinEvent; {"available": bool, "boot_time_ms": int|None, "slow_startups": list[{app, degradation_ms}], "reason": str}; недоступно (нет прав/не Windows) → available=False + честная reason, без выдуманных чисел.
  - `recommendations(items) -> list[str]` — честные советы (отключить suspicious/медленные), без автоматических действий.
- [ ] **Step 1: RED** — тесты: analyze_startup на фейковых записях (exe существует/нет, suspicious путь, %VAR%); boot_performance с подставным runner (есть события / пустой вывод / ошибка) → available и честные поля; recommendations не пуста для suspicious.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: boot analyzer adapter — startup analysis + honest boot performance`.

### Task 2: adapters/network_intel.py — соединения и трафик

**Files:**
- Create: `src/nexus/adapters/network_intel.py`
- Test: `tests/test_network_intel.py` (новый)

**Interfaces:**
- Produces:
  - `active_connections(limit=200, conn_fn=None, proc_name_fn=None) -> list[dict]` — psutil.net_connections(kind='inet'); каждая: {proto, laddr, raddr, status, pid, process}; process — psutil.Process(pid).name() с AccessDenied/NoSuchProcess → None (честный пропуск); limit режет список.
  - `listening_ports(conn_fn=None) -> list[dict]` — TCP LISTEN: {proto, laddr, pid, process}.
  - `adapter_traffic() -> list[dict]` — psutil.net_io_counters(pernic=True): {adapter, bytes_sent, bytes_recv, packets}; без выдуманных скоростей (скорость — в System Monitor samples).
  - `summary() -> dict` — {connections: n, listening: n, adapters: n, totals}.
- [ ] **Step 1: RED** — тесты с подставными conn_fn/proc_name_fn (есть соединение, процесс без имени → process None, AccessDenied → пропуск); listening_ports фильтрует LISTEN; adapter_traffic на подставном счётчике; limit respected.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: network intelligence adapter — connections, ports, traffic (read-only)`.

### Task 3: modules/resource_planner/service.py — оценка ресурсов моделей

**Files:**
- Create: `src/nexus/modules/resource_planner/__init__.py`, `src/nexus/modules/resource_planner/service.py`
- Test: `tests/test_resource_planner.py` (новый)

**Interfaces:**
- Produces:
  - `parse_gguf_metadata(path) -> dict | None` — читает заголовок GGUF (magic "GGUF", version, tensor_count, metadata_kv_count, KV-пары); возвращает {"architecture", "block_count", "embedding_length", "head_count", "head_count_kv", "key_length"} или None (не GGUF/битый файл/нет ключей). head_count_kv по умолчанию = head_count; key_length по умолчанию = embedding_length // head_count.
  - `estimate(model: dict, context: int = 4096, batch: int = 1, kv_dtype_bytes: int = 2, overhead: float = 0.15) -> dict` — model: {size_bytes, format, path, quantization, name}. Возвращает {"status": "OK"|"UNKNOWN", "estimate": bool, "weights_mb", "kv_per_token_mb", "kv_mb", "total_mb", "feasible_gpu": bool|None, "feasible_cpu": bool|None, "constraints": list[str], "reason": str}. GGUF + size_bytes → точный расчёт KV из метаданных; не-GGUF → оценка только по size_bytes (reason «метаданные недоступны, оценка по размеру»); size_bytes None/файл отсутствует → UNKNOWN.
  - `feasibility(total_mb, gpu_total_mb, ram_available_mb) -> dict` — сравнение, честные ограничения.
- [ ] **Step 1: RED** — тесты: синтезировать минимальный GGUF-заголовок с метаданными (llama, block_count=32, embedding_length=4096, head_count=32, head_count_kv=8, key_length=128) → parse даёт поля; estimate для фейковой модели (size_bytes=4e9, context=4096) → kv_per_token считается из метаданных, total>0, estimate=True; не-GGUF → UNKNOWN или оценка по размеру; size=None → UNKNOWN; embedding_length=0 → без деления на ноль.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: resource planner — GGUF metadata parse + honest VRAM/RAM estimates`.

### Task 4: UI-вкладки + интеграции

**Files:**
- Modify: `src/nexus/ui/pages/windows_control_page.py` (вкладка «Boot Analyzer»)
- Modify: `src/nexus/ui/pages/system_monitor_page.py` (вкладка «Сеть»)
- Modify: `src/nexus/ui/pages/ai_center_page.py` (вкладка «Resource Planner»)
- Modify: `src/nexus/core/control.py` (алиасы + команды «проанализируй загрузку»→windows_control, «сетевые соединения»→system_monitor, «ресурсы модели»→ai_center)
- Test: `tests/test_insights_tabs.py` (новый)

**Interfaces:**
- Produces:
  - Windows Control: вкладка «Boot Analyzer» — таблица автозагрузки (Название, Путь, Класс, exe, Источник, Достоверность) + кнопка «Проанализировать запуск» (boot_performance, честный статус) + «Рекомендации»; всё через run_async.
  - System Monitor: вкладка «Сеть» — таблица активных соединений (Протокол, Локальный, Удалённый, Статус, PID, Процесс) + «Прослушиваемые порты» + итог трафика адаптеров; кнопки «Обновить соединения», «Отменить» (stream с cancel).
  - AI Center: вкладка «Resource Planner» — выбор модели из существующей таблицы моделей, QSpinBox контекста (2048..32768), «Рассчитать» → оценка (вес/КВ/итого, feasible GPU/CPU, ограничения) с явной пометкой «ОЦЕНКА»; UNKNOWN-строки честные.
  - Роутер: «проанализируй загрузку»/«boot» → windows_control; «сетевые соединения»/«соединения» → system_monitor; «ресурсы модели»/«оценка модели» → ai_center.
- [ ] **Step 1: RED** — тесты: вкладки существуют и строятся; boot-анализ заполняет таблицу (подставной startup_entries); network-вкладка заполняет соединения (подставной conn_fn); resource-planner рассчитывает для фейковой GGUF-модели и показывает «ОЦЕНКА»; роутер-команды дают правильные страницы; существующие страницы не сломаны (烟雾 test_all_pages_navigable).
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + верификация половинами (NEX-10).**
- [ ] **Step 5: Commit** `feat: insights tabs — boot analyzer, network intelligence, resource planner`.

### Task 5: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация половинами; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- §6.3: анализ автозагрузки (analyze_startup), расположение exe (exe_exists), влияние на запуск (boot_performance из event log, честный UNKNOWN), рекомендации (recommendations), источник+достоверность (location_class, confidence). Не выдумываем время запуска.
- §6.12: активные соединения (active_connections), порты (listening_ports), адаптеры/трафик (adapter_traffic), скорость/объём (summary + существующие samples). Без сканирования/перехвата.
- §6.11: оценка VRAM/RAM (estimate из GGUF-метаданных или размера), возможность запуска GPU/CPU (feasibility), ограничения (constraints), пометка «оценка», UNKNOWN при нехватке данных. Модель не запускается.
