# Entity Graph / Data Links Implementation Plan (Release 3.0 increment 9, spec §6 data-links vision)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Граф сущностей / связи данных: узлы = сущности базы знаний (приложения, проекты, AI-модели, заметки, проиндексированные файлы), рёбра = явные связи (knowledge_links) + общие теги (производные). Функциональное представление (таблица связей + «что связано с …» + наглядный граф), всё из реальных данных, read-only.

**Architecture:** `modules/entity_graph/service.py` (build_graph/related из knowledge_items+links+tags), страница `ui/pages/entity_graph_page.py` (граф-визуализация QGraphicsView + таблица связей + related-поиск), registry-модуль + router + palette. Без миграций БД (граф — производное от существующих таблиц).

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 3.0.md` §6 (связи данных / граф сущностей — NEXUS как связанная цифровая среда). Решение пользователя 2026-12-20.

## Global Constraints

- Граф — ПРОИЗВОДНОЕ от существующих таблиц (knowledge_items/links/tags); без новой персистентности, без миграций.
- Никаких декоративных/фиктивных связей: рёбра только из реальных knowledge_links и общих тегов.
- Read-only: граф ничего не изменяет в базе знаний.
- Общие теги: pairwise-рёбра только для групп ≤ cap (иначе O(n²) взрыв); большие группы честно пропускаются (status/подсказка).
- GUI не блокируется: перестроение графа + автосинк через ctx.workers / run_async.
- Честность: пустая база → «граф пуст», не фиктивные узлы.

## Review Focus

- Пустая база знаний → граф пуст (0 узлов), страница не падает, честный статус.
- Тег с группой > cap → pairwise-рёбра не строятся (cap), честная подсказка, не взрыв.
- Дубли рёбер (link + tag между той же парой) → дедупликация.
- related() для узла без связей → пустой список (не падение); для несуществующего id → пусто.
- Автосинк на on_show → apps/projects/models присутствуют как узлы (идемпотентно).
- Визуальный граф: scene item counts = узлы + рёбра (тестируемая структура, не пиксели).
- Роутер/palette: «граф сущностей» → entity_graph; не коллидирует с существующими ветками.

---

### Task 1: entity_graph service — build_graph + related

**Files:**
- Create: `src/nexus/modules/entity_graph/__init__.py`, `src/nexus/modules/entity_graph/service.py`
- Test: `tests/test_entity_graph.py` (новый)

**Interfaces:**
- Produces:
  - `build_graph(ctx, tag_group_cap: int = 50) -> dict` — {"nodes": [{id,kind,title,ref}], "edges": [{from,to,relation,detail}], "stats": {nodes, edges, links, tag_edges, skipped_tag_groups}}; nodes из knowledge_items; edges из knowledge_links (relation="link", detail=kind) + общие теги (relation="tag", detail=tag_name, pairwise для групп 2..cap); дедуп по (from,to,relation).
  - `related(ctx, item_id) -> list[dict]` — [{neighbor_id, neighbor_title, relation, detail}] через links + общие теги; пусто для узла без связей / несуществующего id.
  - `stats(ctx) -> dict` — краткая сводка (узлы/рёбра по relation) для статуса.
- [ ] **Step 1: RED** — тесты: build_graph на синтетических knowledge_items + links + tags → узлы/рёбра корректны; link-ребро + tag-ребро между той же парой → дедуп; тег-группа > cap → skipped_tag_groups, без pairwise; related() соседи + пусто для изолированного/несуществующего; stats.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: entity graph service — nodes/edges from knowledge links + shared tags`.

### Task 2: Страница + registry + router + palette

**Files:**
- Modify: `src/nexus/core/module_registry.py` (ModuleInfo("entity_graph", "Entity Graph", 15, "Граф сущностей: связи приложений, проектов, моделей, заметок", True))
- Create: `src/nexus/ui/pages/entity_graph_page.py`
- Modify: `src/nexus/ui/main_window.py` (factory)
- Modify: `src/nexus/core/control.py` (алиас «граф сущностей connections связи» + ветка «граф сущностей»/«связи данных» → entity_graph)
- Test: `tests/test_entity_graph_page.py` (новый)

**Interfaces:**
- Produces:
  - `EntityGraphPage(ctx)`: on_show → sync_references (автосинк apps/projects/models) затем build_graph через run_async; QGraphicsView-визуализация (узлы — текстовые элементы по круговому layout, рёбра — линии; link-рёбра сплошные, tag-рёбра полупрозрачные); таблица связей (Откуда → Связь → Куда) с фильтром relation; related-поиск (выбор сущности → список соседей); статус «Узлов: N · Связей: M (link: X, tag: Y)» или «Граф пуст».
  - Роутер: «граф сущностей»/«связи данных»/«граф» → ("page", "entity_graph").
- [ ] **Step 1: RED** — тесты: страница строится; on_show заполняет узлы (синтетические knowledge_items); таблица связей содержит link+tag рёбра; related-поиск возвращает соседей; роутер-команды → entity_graph; smoke-навигация ( страница не NotImplementedPage).
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + верификация половинами (NEX-10).**
- [ ] **Step 5: Commit** `feat: entity graph page — visual graph + connections table + related lookup`.

### Task 3: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация половинами; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- Связи данных: рёбра из реальных knowledge_links + общих тегов (производных), узлы из knowledge_items (apps/projects/models/notes/files через автосинк). Без фиктивных связей.
- Граф сущностей: визуализация (QGraphicsView) + таблица связей + related-поиск — функциональное представление, не декорация.
- Read-only, без миграций (производное от существующих таблиц).
