# Entity Graph Deepening — processes/events/tools as nodes (Release 3.0 increment 10, spec §6 data-links)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Углубить граф сущностей: узлы — не только knowledge-сущности, но и **инструменты** (детектированные), **процессы** (запущенные), **события** (activity_log). Рёбра из реальных соответствий: проект→инструмент (requires, через Dependency Intelligence), процесс→приложение (runs, по пути exe), процесс→проект (in, по префиксу пути), событие→приложение (launch, по «launch X»). Read-only, без миграций.

**Architecture:** `build_graph(ctx, include_runtime=False, tools=None, procs=None, events_limit=50)` — при include_runtime добавляет tool/process/event узлы + рёбра; источники инъектируемы для тестов (tools/procs), иначе из ctx (detect_all/detect_msvc, monitor.latest_procs, activity_log). Страница请求 include_runtime=True; визуал краcit узлы по kind; статус — счётчики по kind.

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6 (связи данных / граф сущностей). Решение пользователя 2026-12-20.

## Global Constraints

- Узлы/рёбра — только из РЕАЛЬНЫХ данных (detect_all, monitor.latest_procs, activity_log, AppStore/ProjectStore, knowledge_links/tags). Никаких фиктивных связей.
- Read-only: граф ничего не изменяет (кроме идемпотентного автосинка на on_show, уже существующего).
- Рёбра: project→tool «requires» (analyze_project), process→app «runs» (exe path == app path), process→project «in» (exe под путём проекта), event→app «launch» (action «launch X» → приложение по имени).
- Кэпы для читабельности: процессы — топ-40 по rss; события — latest 50; инструменты — все найденные.
- GUI не блокируется: build_graph(include_runtime=True) через run_async (detect_all — subprocess, вне GUI).
- Честность: нет соответствия → узел изолирован (не выдуманное ребро); источник недоступен →try/except, граф строится без него.
- relate()/stats() по умолчанию include_runtime=False (быстро, только знания); страница — True.

## Review Focus

- include_runtime=False → граф как в инкременте 9 (только знания), без регрессии существующих тестов.
- Пустые источники (нет monitor / нет apps / пустой activity_log) → граф без runtime-узлов, не падение.
- Проект без knowledge_item (ref не совпадает) → нет ребра requires (не падение).
- Процесс без exe / exe не совпал ни с чем → изолированный process-узел.
- Событие «launch X» без приложения X → изолированный event-узел.
- Дедуп рёбер (from,to,relation) при смешанных id (int knowledge + str tool/proc/event).
- Кэпы: >40 процессов → топ-40 по rss; >50 событий → latest 50.
- Визуал: узлы крашены по kind; рёбра по relation (сплошные/пунктир); fitInView охватывает все.
- Роутер/palette не сломаны; smoke-навигация зелёная.

---

### Task 1: service — runtime-узлы и рёбра

**Files:**
- Modify: `src/nexus/modules/entity_graph/service.py`
- Test: `tests/test_entity_graph.py` (дополнить)

**Interfaces:**
- `build_graph(ctx, tag_group_cap=50, include_runtime=False, tools=None, procs=None, events_limit=50)`:
  - include_runtime=False → как прежде (знания + link/tag рёбра).
  - include_runtime=True → + tool-узлы (`tool:<id>`, kind "tool"), process-узлы (`proc:<pid>`, kind "process", топ-40 по rss), event-узлы (`event:<id>`, kind "event", latest events_limit); рёбра: project→tool «requires» (analyze_project + ref `project:<id>`), app→process «runs» (exe path == app path, ref `app:<id>`), process→project «in» (exe под путём проекта), event→app «launch» («launch X» → app по имени).
  - stats дополняется `by_kind` (счётчики узлов по kind) и `relations` (счётчики рёбер по relation).
- Источники инъектируемы (tools/procs) для тестов; default из ctx (detect_all/detect_msvc, monitor.latest_procs, activity_log) с try/except.
- [x] **Step 1: RED** — тесты: include_runtime=False без регрессии (существующие 6 зелёные); tool-узлы + project→tool requires (проект techs=["Python"], tools python/pip found, knowledge_item ref project:<id>); process→app runs (exe == app path); process→project in (exe под путём проекта); event→app launch («launch MyApp» + приложение MyApp); пустые источники (нет procs/monitor) → без runtime-узлов, не падение; проект без knowledge_item → нет requires-ребра; кэпы (50 процессов → 40); by_kind/relations в stats; дедуп смешанных id.
- [x] **Step 2: Run — FAIL.**
- [x] **Step 3: Implement.**
- [x] **Step 4: Run — PASS + существующие test_entity_graph зелёные.**
- [x] **Step 5: Commit** `feat: entity graph runtime nodes — tools/processes/events with real edges`.

### Task 2: страница — runtime-узлы в визуале + статус + фильтр kind

**Files:**
- Modify: `src/nexus/ui/pages/entity_graph_page.py`
- Test: `tests/test_entity_graph_page.py` (дополнить)

**Interfaces:**
- refresh_graph: work() → sync_references + build_graph(ctx, include_runtime=True).
- _draw_visual: цвет узла по kind (знания — синий, tool — зелёный, process — оранжевый, event — серый); цвет/стиль ребра по relation (link/requires/runs сплошные, tag/in/launch пунктир); fitInView охватывает все.
- Статус: «Узлов: N (знаний X · инструментов Y · процессов Z · событий W) · Связей: M».
- Фильтр kind (combo: все/знания/инструменты/процессы/события) — фильтрует визуал + таблицу связей + related-combo.
- related-combo: все узлы с префиксами kind.
- [x] **Step 1: RED** — тесты: on_show строит граф с runtime-узлами (инъекция не возможна через страницу — используем реальные: вставка app+project+event в БД, monitor=None → tool-узлы из detect_all? нет — detect_all реальный медленный; лучше: страница тест через monkeypatch eg.build_graph? нет. Используем: вставка knowledge_items + apps + projects + activity_log; procs через monkeypatch ctx.monitor? Сложно. Альтернатива: протестировать статус/визуал на графе без процессов (monitor None) — tool-узлы из detect_all реальны (медленно, но ok в тесте? detect_all ~1-3s). Хм. Лучше: page тест через monkeypatch service.build_graph чтобы вернуть фиксированный граф с runtime-узлами, проверить рендер (цвета/статус/фильтр). + service-тесты (Task 1) покрывают логику.
- [x] **Step 2: Run — FAIL.**
- [x] **Step 3: Implement.**
- [x] **Step 4: Run — PASS + верификация половинами (NEX-10).**
- [x] **Step 5: Commit** `feat: entity graph page — runtime node colors, kind filter, status counts`.

### Task 3: Документация + релиз

- [x] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация половинами; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- Узлы: знания (существ.) + инструменты (detect_all+msvc) + процессы (monitor.latest_procs топ-40 rss) + события (activity_log latest 50).
- Рёбра из реальных соответствий (path match / ref match / action parse), без выдуманных.
- Read-only производное, без миграций; include_runtime параметр (related/stats по умолчанию False — быстро).
- Честность: нет соответствия → изолированный узел; источник недоступен → граф без него.
