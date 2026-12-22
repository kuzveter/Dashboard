# Extended Plugins Implementation Plan (Release 3.0 increment 8, spec §19 Plugin Manager + §6 vision)

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** Плагины расширяют NEXUS: предоставляют **команды** (в палитре + NEXUS CONTROL), **источники данных** и **виджеты** (просмотр на странице плагина). Всё — за уже существующим гейтом EXECUTE_PLUGIN + default-deny разрешениями; выполнение команды/чтение провайдера гейтятся разрешением плагина.

**Architecture:** `PluginContext.register_command/register_data_source/register_widget` → хранилище метаданных в БД (миграция 7: plugin_commands, plugin_providers) + in-memory хендлеры активного плагина; `PluginManager.run_command/read_provider` (гейт: плагин загружен + permission выдано); интеграция: NEXUS CONTROL router (alias по title команды), run_search_action ветка "plugin_command", палитра (merge active_commands), страница Plugin Manager (команды/данные/виджеты выбранного плагина).

**Spec:** `FINAL MASTER DEVELOPMENT PROMPT 2.0.md` §19 MODULE 14 — PLUGIN MANAGER (Plugin API, Lifecycle, Безопасность: «не запускать неподтверждённые», «отдельные разрешения», «регистрация, загрузка и управление должны действительно работать»). Решение пользователя 2026-12-20: расширенные плагины (команды/виджеты/источники данных).

## Global Constraints

- Никакого исполнения кода плагина ДО гейта EXECUTE_PLUGIN + явной выдачи разрешений (существовавшая модель, не ослаблять).
- Команда/провайдер плагина исполняются ТОЛЬКО если плагин активен (загружен) И его разрешение (если требуется командой) выдано; иначе честный отказ.
- Хендлеры плагинов — функции уже загруженного модуля; в БД хранятся только метаданные (id/title/permission/kind/name), не вызываемые объекты.
- Ошибки хендлера плагина ловятся и логируются честно (не роняют ядро; см. существующий паттерн activate/deactivate).
- Деактивация плагина очищает его in-memory команды/провайдеры.
- GUI не блокируется; чтение данных/виджетов — синхронно (быстрые fn плагинов), но с try/except.
- Миграция БД только через MIGRATIONS; параметризованные запросы; каскады на удаление плагина.

## Review Focus

- Плагин не активен → run_command/read_provider отказывают честно (не «пустой успех»).
- Команда требует разрешение, не выданное плагину → отказ (default-deny).
- Хендлер плагина бросает исключение → ловится, логируется, ядро живо.
- Деактивация → команды/провайдеры исчезают; повторная активация → регистрируются заново.
- Миграция 7 на существующей БД v6 → аддитивна, каскады.
- Роутер/палитра: команда плагина с пустым title или дубль id → без краха; исполнение через единую точку.
- Виджет/дата-источник возвращает не-сериализуемое/большое → страница показывает честно (str/repr, без падение).

---

### Task 1: Миграция 7 + PluginContext API + PluginManager storage/run/read

**Files:**
- Modify: `src/nexus/core/migrations.py` (миграция 7)
- Modify: `src/nexus/core/plugin_manager.py`
- Test: `tests/test_plugins_extended.py` (новый)

**Interfaces:**
- Produces:
  - миграция 7: `plugin_commands(plugin_row_id INTEGER REFERENCES plugins(id) ON DELETE CASCADE, command_id TEXT, title TEXT, permission TEXT, PRIMARY KEY(plugin_row_id, command_id))`; `plugin_providers(plugin_row_id … CASCADE, kind TEXT, name TEXT, PRIMARY KEY(plugin_row_id, name))` (kind: "data"|"widget").
  - `PluginContext.register_command(command_id, title, handler, permission=None) -> None`; `register_data_source(name, fn) -> None`; `register_widget(name, fn) -> None`.
  - `PluginManager.commands_for(plugin_id) -> list[dict]` (command_id,title,permission — из БД); `providers_for(plugin_id, kind=None) -> list[dict]` (kind,name); `active_commands() -> list[dict]` (plugin_id,command_id,title,permission — только активные плагины); `run_command(plugin_id, command_id) -> dict` {"ok":bool,"result"/"error"}; `read_provider(plugin_id, name) -> dict` {"ok":bool,"data"/"error"}.
  - гейт run_command/read_provider: плагин в self.loaded И (permission is None ИЛИ pctx.has(permission)); иначе {"ok":False,"error":…}.
  - deactivate очищает in-memory команды/провайдеры плагина.
- [ ] **Step 1: RED** — тесты (синтетический плагин через make_plugin-паттерн): activate плагина с register_command/register_data_source/register_widget → commands_for/providers_for возвращают метаданные; run_command без активации → ok False; run_command с выданным permission → ok True + результат хендлера; run_command с невыданным permission → ok False; хендлер бросает → ok False + error, ядро живо; read_provider data/widget → данные; deactivate → команды/провайдеры пустые; active_commands только активные; миграция version()==7.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: extended plugins — command/data-source/widget API with permission gating (migration 7)`.

### Task 2: Интеграция — роутер + run_search_action + палитра

**Files:**
- Modify: `src/nexus/core/control.py` (ветка под active plugin commands по title)
- Modify: `src/nexus/ui/main_window.py` (ветка "plugin_command" в run_search_action)
- Modify: `src/nexus/ui/components/command_palette.py` (merge active_commands в _refill)
- Test: `tests/test_plugins_extended.py` (дополнить)

**Interfaces:**
- Produces:
  - роутер: если q совпадает с title активной команды плагина (точное/подстрока) → {"status":"DONE","text":…,"action":("plugin_command", f"{plugin_id}:{command_id}")}; иначе fall-through. Пустые title игнорируются.
  - run_search_action "plugin_command": parse "plugin_id:command_id" → ctx.plugins.run_command → статус «Плагин X: результат/ошибка»; ok False → честный статус.
  - палитра: _refill добавляет active_commands как Command-совместимые (id=f"plugin:{pid}:{cid}", title, category="Плагин", handler→("plugin_command", "pid:cid"), keywords="плагин"); execution через run_search_action.
- [ ] **Step 1: RED** — тесты: роутер «<title команды плагина>» → action plugin_command; неизвестный title → fall-through (UNKNOWN/другая ветка); run_search_action plugin_command (активный плагин) → статус с результатом; run_search_action plugin_command (неактивный/нет permission) → честный отказ; палитра показывает команду плагина (matches_count включает) и выполняет её.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS.**
- [ ] **Step 5: Commit** `feat: extended plugins — router + palette + run_search_action integration`.

### Task 3: Страница Plugin Manager — команды/данные/виджеты плагина

**Files:**
- Modify: `src/nexus/ui/pages/plugin_manager_page.py`
- Test: `tests/test_plugins_extended.py` (дополнить)

**Interfaces:**
- Produces: для выбранного плагина — секция «Предоставляет»: таблица команд (id/title/permission + «Выполнить»), таблица провайдеров (kind/name + «Показать» → данные/виджет в QLabel/QPlainTextEdit). Кнопки гейтятся PluginManager (run_command/read_provider). Честный статус при отказе/ошибке.
- [ ] **Step 1: RED** — тесты: страница строится; активный плагин с командой → таблица команд содержит её; «Выполнить» (выданный permission) → статус с результатом; неактивный → команды пустые; «Показать» дата-источник → данные в выводе; ошибка хендлера → честный статус.
- [ ] **Step 2: Run — FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run — PASS + верификация блоками (NEX-10).**
- [ ] **Step 5: Commit** `feat: extended plugins — plugin manager page surfaces commands/data/widgets`.

### Task 4: Документация + релиз

- [ ] CHANGELOG, PROJECT_STATUS, docs/04_modules.md, RELEASE_NOTES; верификация блоками; PyInstaller; robocopy; живой запуск EXE; коммит; push (credentials — иначе локально); память проекта.

## Self-review

- §19 Plugin API: идентификатор/название/версия/описание/автор/зависимости/точка входа/разрешения/состояние — уже есть; добавлены команды/дата-источники/виджеты как расширяемая поверхность плагина.
- §19 Безопасность: исполнение только за EXECUTE_PLUGIN + выданными разрешениями; команда гейтится permission плагина; «регистрация, загрузка и управление действительно работают» — да (real DB + in-memory handlers, не фиктивный список).
- Lifecycle: discovery/validation/registration/initialization(activate)/activation/deactivation/unload — extend активации регистарцией команд; деактивация очищает.
