"""Registry and lifecycle of long-running services (spec 2.0 §23 core/service_manager.py).
States: STOPPED / RUNNING / FAILED. Failures never propagate to the caller — they are recorded."""
import logging

log = logging.getLogger("nexus.services")


class ServiceManager:
    def __init__(self):
        self._services: dict[str, dict] = {}

    def register(self, name: str, start=None, stop=None) -> None:
        self._services[name] = {"start": start, "stop": stop, "state": "STOPPED", "detail": ""}

    def start(self, name: str) -> str:
        s = self._services.get(name)
        if s is None:
            raise KeyError(name)
        if s["state"] == "RUNNING":
            return "RUNNING"
        try:
            detail = s["start"]() if s["start"] else ""
            s["state"], s["detail"] = "RUNNING", str(detail or "")
        except Exception as e:
            s["state"], s["detail"] = "FAILED", f"{type(e).__name__}: {e}"
            log.exception("service %s failed to start", name)
        return s["state"]

    def stop(self, name: str) -> str:
        s = self._services.get(name)
        if s is None:
            raise KeyError(name)
        if s["state"] != "RUNNING":
            return s["state"]
        try:
            if s["stop"]:
                s["stop"]()
        except Exception:
            log.exception("service %s failed to stop cleanly", name)
        s["state"], s["detail"] = "STOPPED", ""
        return "STOPPED"

    def start_all(self) -> None:
        for name, s in list(self._services.items()):
            if s["state"] == "STOPPED":
                self.start(name)

    def stop_all(self) -> None:
        for name in list(self._services):
            self.stop(name)

    def status(self) -> list[dict]:
        return [{"name": n, "state": s["state"], "detail": s["detail"]} for n, s in self._services.items()]

    def state(self, name: str) -> str:
        return self._services[name]["state"]
