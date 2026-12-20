from nexus.core.config import Config, DEFAULTS
from nexus.core.event_bus import EventBus


def test_config_roundtrip(tmp_path):
    p = tmp_path / "c.json"
    c = Config(p); c.set("theme", "LIGHT")
    assert Config(p).get("theme") == "LIGHT"


def test_config_corrupt_falls_back(tmp_path):
    p = tmp_path / "c.json"; p.write_text("{broken")
    c = Config(p)
    assert c.get("theme") == DEFAULTS["theme"] and c.load_error
    assert p.with_suffix(".json.corrupt").exists()


def test_bus_isolates_failures():
    bus, got = EventBus(), []
    bus.subscribe("t", lambda p: 1 / 0)
    bus.subscribe("t", got.append)
    assert bus.publish("t", 5) == 2 and got == [5]
