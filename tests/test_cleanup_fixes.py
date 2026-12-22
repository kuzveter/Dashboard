"""Final-cleanup fix-pass tests (deferred minors batch 1)."""
from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


# --- palette: одиночный клик не выполняет (только itemActivated) ---
def test_palette_single_click_does_not_execute(window, mini_ctx, qtbot):
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    before = window.current_page
    if p.list.count():
        p.list.itemClicked.emit(p.list.item(0))   # эмуляция одиночного клика
    assert window.current_page == before          # не выполнилось


# --- base.run_async: busy сбрасывается при исключении submit (не течёт навсегда) ---
def test_run_async_resets_busy_on_submit_error(window, mini_ctx, qtbot, monkeypatch):
    page = window.pages["developer_center"]
    errs = []
    def boom(*a, **k):
        raise RuntimeError("pool torn down")
    monkeypatch.setattr(mini_ctx.workers, "submit", boom)
    page.run_async(mini_ctx, lambda: 1, lambda r: None, lambda e: errs.append(e), key="testsec")
    assert page._section_busy("testsec") is False
    assert errs                                   # on_error вызван честно


# --- router: «запусти …» находит кириллическое приложение (nlower-поиск + точное совпадение, реальный путь) ---
def test_router_zapusti_cyrillic_app(mini_ctx):
    from nexus.core.control import CommandRouter
    mini_ctx.db.execute("INSERT INTO applications(name, path, source, discovered_at) VALUES(?, ?, ?, ?)",
                        ("Калькулятор", r"C:\Windows\System32\calc.exe", "test", "2026-12-20T00:00:00"))
    res = CommandRouter(mini_ctx, None).route("запусти калькулятор")   # раньше ASCII-LIKE не находил «Калькулятор»
    assert res["status"] == "DONE" and res["action"][0] == "launch_app"


# --- router: «открой сеть» → system_monitor (алиас) ---
def test_router_open_network(mini_ctx):
    from nexus.core.control import CommandRouter
    assert CommandRouter(mini_ctx, None).route("открой сеть")["action"] == ("page", "system_monitor")


# --- MODULE_KEYWORDS: новые модули ищутся по-русски в палитре ---
def test_palette_russian_keywords_new_modules(window, mini_ctx, qtbot):
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    p.filter_input.setText("окружение")
    assert p.matches_count() >= 1                 # developer_center команда теперь находится


# --- boot_analyzer: C:\Windows\Temp → suspicious; «\template» не ложное срабатывание ---
def test_location_class_windows_temp_and_template():
    from nexus.adapters.boot_analyzer import _location_class
    assert _location_class(r"C:\Windows\Temp\evil.exe") == "suspicious"
    assert _location_class(r"C:\Program Files\Template\app.exe") == "system"
    assert _location_class(r"C:\Windows\System32\cmd.exe") == "system"


# --- resource_planner: формулировка «всего VRAM» (передаётся total, не free) ---
def test_feasibility_vram_wording():
    from nexus.modules.resource_planner.service import feasibility
    res = feasibility(8000, gpu_total_mb=4096)
    assert any("всего" in c and "VRAM" in c for c in res["constraints"])


# --- nexus_memory: кириллический регистронезависимый поиск (nlower) ---
def test_knowledge_search_cyrillic_case_insensitive(mini_ctx):
    from nexus.modules.nexus_memory.store import KnowledgeStore
    store = KnowledgeStore(mini_ctx.db)
    store.add_item("note", "Диски и разделы")
    assert len(store.items(search="диски")) == 1      # «Диски» !~ «диски» было бы без nlower


# --- nexus_memory: осиротевшие теги не копятся ---
def test_set_tags_cleans_orphans(mini_ctx):
    from nexus.modules.nexus_memory.store import KnowledgeStore
    store = KnowledgeStore(mini_ctx.db)
    iid = store.add_item("note", "X")
    store.set_tags(iid, ["temp_tag"])
    assert store.tags()
    store.set_tags(iid, [])
    assert store.tags() == []                          # осиротевший тег вычищен


# --- nexus_memory: link() валидирует существование и не дублирует ---
def test_link_validation_and_no_duplicates(mini_ctx):
    from nexus.modules.nexus_memory.store import KnowledgeStore
    store = KnowledgeStore(mini_ctx.db)
    a = store.add_item("note", "A")
    b = store.add_item("note", "B")
    store.link(a, b)
    store.link(a, b)                                   # дубль — не падает, не дублируется
    assert len(store.item(a)["links"]) == 1
    with pytest.raises(ValueError):
        store.link(a, 99999)                           # отсутствующая запись → чистый ValueError


# --- resource_planner: глубина GGUF-массивов ограничена (без RecursionError) ---
def test_gguf_nested_array_no_recursion_error(tmp_path):
    import struct
    def nested(depth):
        if depth <= 1:
            return struct.pack("<I", 4) + struct.pack("<Q", 1) + struct.pack("<I", 42)
        return struct.pack("<I", 9) + struct.pack("<Q", 1) + nested(depth - 1)
    key = b"general.architecture"
    kv = struct.pack("<Q", len(key)) + key + struct.pack("<I", 9) + nested(6)
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", 1) + kv
    p = tmp_path / "nested.gguf"
    p.write_bytes(data)
    from nexus.modules.resource_planner.service import parse_gguf_metadata
    assert parse_gguf_metadata(str(p)) is None          # cap глубины → struct.error → None, не крах


# --- dependency_intelligence: version_conflicts использует version_arg per exe (не хардкод --version) ---
def test_version_conflicts_uses_per_exe_version_arg():
    from nexus.modules.dependency_intelligence.service import version_conflicts
    calls = []
    def runner(args, timeout=10):
        calls.append(args)
        return 0, "537.58\n", ""
    dups = [{"name": "nvidia-smi.exe", "paths": [r"C:\a\nvidia-smi.exe", r"C:\b\nvidia-smi.exe"]}]
    version_conflicts(dups, runner)
    assert calls and "--query-gpu=driver_version" in calls[0]


# --- тест-пробелы инкремента 4: git-путь с пробелами/кириллицей + refresh_path ---
def test_git_status_path_with_spaces_and_cyrillic(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("git"):
        pytest.skip("git not available")
    from nexus.adapters.development import git_status
    d = tmp_path / "мой проект test"
    d.mkdir()
    for args in (["git", "init", "-b", "main", str(d)],
                 ["git", "-C", str(d), "config", "user.email", "t@t"],
                 ["git", "-C", str(d), "config", "user.name", "T"]):
        subprocess.run(args, capture_output=True, check=False)
    (d / "f.txt").write_text("x")
    subprocess.run(["git", "-C", str(d), "add", "f.txt"], capture_output=True, check=False)
    subprocess.run(["git", "-C", str(d), "commit", "-m", "init"], capture_output=True, check=False)
    st = git_status(str(d))                       # путь с пробелами/кириллицей — аргументы списком, без shell
    assert st["is_repo"] and st["branch"] == "main"


def test_developer_refresh_path(window, mini_ctx, qtbot):
    page = window.pages["developer_center"]
    idx = [page.tabs.tabText(i) for i in range(page.tabs.count())].index("PATH")
    page.tabs.setCurrentIndex(idx)
    page.refresh_path()
    qtbot.waitUntil(lambda: page.path_t.rowCount() >= 1, timeout=5000)
    assert "Записей PATH" in page.path_l.text()
