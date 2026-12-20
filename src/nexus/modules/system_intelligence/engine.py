"""Diagnostic rules. Never concludes from a single measurement: every rule needs a sustained window."""
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Finding:
    key: str
    severity: str            # warning | critical | info
    title: str
    detected_at: str
    evidence: list[str]
    confidence: str          # высокая | средняя | низкая
    kind: str                # fact | assumption
    check: str


def _ts(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Thresholds:
    cpu_high: float = 90.0
    cpu_window_s: float = 60.0
    cpu_ratio: float = 0.8
    ram_rise_pp: float = 10.0
    ram_window_s: float = 300.0
    disk_warn: float = 90.0
    disk_crit: float = 95.0
    disk_confirmations: int = 3
    proc_cpu: float = 50.0
    proc_window_s: float = 60.0
    proc_min_samples: int = 4
    app_errors: int = 3


class IntelligenceEngine:
    def __init__(self, th: Thresholds | None = None):
        self.th = th or Thresholds()
        self.hist: deque = deque(maxlen=4000)
        self.proc_hist: deque = deque(maxlen=800)   # (ts, {pid: (name, cpu)})
        self.disk_hits: dict[str, int] = {}
        self.known_disks: set[str] = set()
        self.error_times: deque = deque(maxlen=100)

    def record_app_error(self, ts: float) -> None:
        self.error_times.append(ts)

    def feed(self, s: dict) -> list[Finding]:
        ts = s["ts"]
        self.hist.append((ts, s.get("cpu"), s.get("ram")))
        if s.get("procs"):
            self.proc_hist.append((ts, {p["pid"]: (p["name"], p["cpu"]) for p in s["procs"]}))
        out: list[Finding] = []
        for f in (self._cpu(ts), self._ram(ts), *self._disks(ts, s.get("disks")), *self._procs(ts), self._errors(ts)):
            if f:
                out.append(f)
        return out

    def _window(self, ts, seconds, idx):
        return [(t, v[idx - 1]) for t, *v in ((h[0], h[1], h[2]) for h in self.hist) if ts - t <= seconds and v[idx - 1] is not None]

    def _cpu(self, ts):
        th = self.th
        w = self._window(ts, th.cpu_window_s, 1)
        if not w or w[-1][0] - w[0][0] < th.cpu_window_s * 0.9 or len(w) < 5:
            return None
        hi = sum(1 for _, v in w if v >= th.cpu_high)
        if hi / len(w) < th.cpu_ratio:
            return None
        avg = sum(v for _, v in w) / len(w)
        return Finding("cpu_high", "warning", "Длительная высокая загрузка CPU", _ts(ts),
                       [f"{hi} из {len(w)} измерений за {int(th.cpu_window_s)} с ≥ {th.cpu_high:.0f}%", f"среднее {avg:.0f}%"],
                       "высокая" if len(w) >= 30 else "средняя", "fact",
                       "Откройте System Monitor → Процессы и найдите источник нагрузки.")

    def _ram(self, ts):
        th = self.th
        w = self._window(ts, th.ram_window_s, 2)
        if len(w) < 10 or w[-1][0] - w[0][0] < th.ram_window_s * 0.9:
            return None
        n = max(1, len(w) // 4)
        first, last = sum(v for _, v in w[:n]) / n, sum(v for _, v in w[-n:]) / n
        mono = sum(1 for a, b in zip(w, w[1:]) if b[1] >= a[1] - 0.3) / (len(w) - 1)
        if last - first < th.ram_rise_pp or mono < 0.8:
            return None
        return Finding("ram_growth", "warning", "Необычный рост использования RAM", _ts(ts),
                       [f"{first:.0f}% → {last:.0f}% за {int(w[-1][0] - w[0][0])} с", f"монотонность {mono:.0%}"],
                       "средняя", "assumption",
                       "Возможна утечка памяти. Проверьте процессы с растущим RSS; рост может быть и штатной загрузкой данных.")

    def _disks(self, ts, disks):
        out = []
        if disks is None:
            return out
        th, cur = self.th, set()
        for d in disks:
            m = d["mount"]
            cur.add(m)
            if d.get("readonly"):   # read-only volumes (images, installers) are full by design
                continue
            pct = d.get("percent")
            level = None if pct is None else "critical" if pct >= th.disk_crit else "warning" if pct >= th.disk_warn else None
            self.disk_hits[m] = self.disk_hits.get(m, 0) + 1 if level else 0
            if level and self.disk_hits[m] >= th.disk_confirmations:
                out.append(Finding(f"disk_full:{m}", level, f"Диск {m} почти заполнен", _ts(ts),
                                   [f"заполнено {pct:.1f}% в {self.disk_hits[m]} проверках подряд"], "высокая", "fact",
                                   "Освободите место или перенесите данные."))
            if pct is None:
                out.append(Finding(f"disk_unavailable:{m}", "warning", f"Диск {m} недоступен", _ts(ts),
                                   [d.get("status", "нет данных")], "средняя", "fact", "Проверьте подключение устройства."))
        for m in self.known_disks - cur:
            out.append(Finding(f"disk_missing:{m}", "warning", f"Диск {m} пропал из системы", _ts(ts),
                               [f"{m} был виден ранее, сейчас отсутствует"], "средняя", "fact",
                               "Проверьте подключение устройства (возможно, съёмный диск отключён штатно)."))
        self.known_disks |= cur   # disappeared disks stay "known" so the finding persists
        return out

    def _procs(self, ts):
        th = self.th
        w = [(t, d) for t, d in self.proc_hist if ts - t <= th.proc_window_s]
        if len(w) < th.proc_min_samples:
            return []
        out = []
        pids = set(w[0][1])
        for _, d in w[1:]:
            pids &= set(d)
        for pid in pids:
            vals = [d[pid][1] for _, d in w]
            name = w[-1][1][pid][0]
            if min(vals) >= th.proc_cpu and name.lower() not in ("system idle process",):
                out.append(Finding(f"proc_hot:{name}", "warning", f"Процесс {name} долго нагружает CPU", _ts(ts),
                                   [f"PID {pid}: CPU ≥ {min(vals):.0f}% во всех {len(vals)} замерах за {int(th.proc_window_s)} с"],
                                   "высокая", "fact", "Проверьте, ожидаема ли эта нагрузка; при необходимости завершите процесс вручную."))
        return out

    def _errors(self, ts):
        recent = [t for t in self.error_times if ts - t <= 600]
        if len(recent) < self.th.app_errors:
            return None
        return Finding("app_errors", "warning", "Повторяющиеся ошибки NEXUS DESK", _ts(ts),
                       [f"{len(recent)} ошибок за 10 минут"], "высокая", "fact", "См. data/logs/nexus.log.")
