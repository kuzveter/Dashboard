import logging
import threading
from collections import defaultdict
from typing import Callable

log = logging.getLogger("nexus.event_bus")


class EventBus:
    """Thread-safe synchronous pub/sub. A failing handler never breaks others."""

    def __init__(self):
        self._subs: dict[str, list[Callable]] = defaultdict(list)
        self._lock = threading.Lock()

    def subscribe(self, topic: str, handler: Callable) -> None:
        with self._lock:
            self._subs[topic].append(handler)

    def unsubscribe(self, topic: str, handler: Callable) -> None:
        with self._lock:
            if handler in self._subs.get(topic, []):
                self._subs[topic].remove(handler)

    def publish(self, topic: str, payload=None) -> int:
        with self._lock:
            handlers = list(self._subs.get(topic, []))
        for h in handlers:
            try:
                h(payload)
            except Exception:
                log.exception("handler failed for topic %s", topic)
        return len(handlers)
