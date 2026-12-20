"""NVIDIA via nvidia-smi. Absent GPU -> available=False, no fake values."""
import shutil
import subprocess
import sys

QUERY = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr,clocks.mem,driver_version"
FIELDS = ["name", "util", "mem_used_mb", "mem_total_mb", "temp_c", "power_w", "clock_gr", "clock_mem", "driver"]


def _num(v: str):
    try:
        return float(v)
    except ValueError:
        return None  # "[N/A]" etc.


def parse_gpu_csv(text: str) -> list[dict]:
    gpus = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < len(FIELDS):
            continue
        g = {"name": parts[0], "driver": parts[8]}
        for k, v in zip(FIELDS[1:8], parts[1:8]):
            g[k] = _num(v)
        gpus.append(g)
    return gpus


def parse_compute_apps(text: str) -> dict[int, float]:
    res = {}
    for line in text.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 2 and p[0].isdigit():
            v = _num(p[1])
            if v is not None:
                res[int(p[0])] = v
    return res


def _run(args, timeout=5) -> str | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, **kw)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def read_gpus() -> dict:
    out = _run([f"--query-gpu={QUERY}", "--format=csv,noheader,nounits"])
    if out is None:
        return {"available": False, "reason": "NVIDIA GPU / nvidia-smi не обнаружены", "gpus": []}
    gpus = parse_gpu_csv(out)
    return {"available": bool(gpus), "reason": "" if gpus else "nvidia-smi не вернул устройств", "gpus": gpus}


def read_compute_apps() -> dict[int, float]:
    out = _run(["--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
    return parse_compute_apps(out) if out else {}
