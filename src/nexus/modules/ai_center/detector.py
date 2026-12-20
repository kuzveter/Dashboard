"""AI tool and model discovery. Detection only: nothing is started, downloaded or sent anywhere.
Version is read with `--version` from a known tool's executable (5 s timeout) when it is found."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

import psutil

log = logging.getLogger("nexus.ai")
HOME = Path.home()


@dataclass
class ToolSpec:
    name: str
    kind: str          # CLI | GUI | Server | Library
    purpose: str
    exes: list[str]
    dirs: list[str]    # candidate install dirs (with env vars expanded)
    config_dirs: list[str]
    version_arg: str | None = "--version"


def _win(*p):
    return [os.path.expandvars(x) for x in p]


SPECS = [
    ToolSpec("Ollama", "Server", "Локальный сервер LLM", ["ollama"], _win(r"%LOCALAPPDATA%\Programs\Ollama", "/usr/local/bin"), [str(HOME / ".ollama")]),
    ToolSpec("LM Studio", "GUI", "GUI для запуска локальных LLM", ["LM Studio"], _win(r"%LOCALAPPDATA%\Programs\LM Studio", r"%LOCALAPPDATA%\LM-Studio"), [str(HOME / ".lmstudio"), str(HOME / ".cache" / "lm-studio")], None),
    ToolSpec("llama.cpp", "CLI", "Движок GGUF (llama-cli / llama-server)", ["llama-server", "llama-cli", "main"], _win(r"%USERPROFILE%\llama.cpp", r"C:\llama.cpp", str(HOME / "llama.cpp")), [], "--version"),
    ToolSpec("GPT4All", "GUI", "Локальный чат-клиент", ["chat", "gpt4all"], _win(r"%LOCALAPPDATA%\nomic.ai\GPT4All", r"C:\Program Files\GPT4All"), [str(HOME / ".cache" / "gpt4all"), os.path.expandvars(r"%LOCALAPPDATA%\nomic.ai\GPT4All")], None),
    ToolSpec("KoboldCpp", "GUI", "GGUF-движок с веб-интерфейсом", ["koboldcpp", "koboldcpp.exe"], _win(str(HOME / "koboldcpp"), r"C:\koboldcpp"), [], None),
    ToolSpec("ComfyUI", "Server", "Графический конвейер Stable Diffusion", [], _win(str(HOME / "ComfyUI"), r"C:\ComfyUI", r"%USERPROFILE%\Documents\ComfyUI", r"%LOCALAPPDATA%\Programs\ComfyUI"), [], None),
    ToolSpec("Stable Diffusion WebUI", "Server", "AUTOMATIC1111 WebUI", [], _win(str(HOME / "stable-diffusion-webui"), r"C:\stable-diffusion-webui"), [], None),
    ToolSpec("Qwen Code", "CLI", "CLI-агент Qwen", ["qwen"], _win(r"%APPDATA%\npm"), [str(HOME / ".qwen")]),
]
SERVER_MARKERS = {"ComfyUI": ["main.py", "comfy"], "Stable Diffusion WebUI": ["launch.py", "webui.py"]}
PY_LIBS = ["torch", "transformers", "llama_cpp_python", "onnxruntime", "diffusers", "vllm", "tensorflow", "accelerate", "safetensors", "sentence-transformers"]


def _version(exe: str, arg: str | None) -> str | None:
    if not arg:
        return None
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([exe, arg], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL, **kw)
        m = re.search(r"\d+\.\d+(?:\.\d+)?[\w.\-]*", (r.stdout or "") + (r.stderr or ""))
        return m.group(0) if m else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _find_exe(spec: ToolSpec) -> tuple[str | None, str]:
    for e in spec.exes:
        p = shutil.which(e)
        if p:
            return p, "PATH"
    for d in spec.dirs:
        for e in spec.exes:
            for cand in (Path(d) / e, Path(d) / f"{e}.exe", Path(d) / f"{e}.cmd"):
                if cand.is_file():
                    return str(cand), "известный каталог"
    return None, ""


def detect_tools(extra_dirs: list[str] | None = None, read_versions: bool = True) -> list[dict]:
    out = []
    for s in SPECS:
        exe, src = _find_exe(s)
        path, status = exe, "DETECTED" if exe else None
        if not exe and s.name in SERVER_MARKERS:
            for d in s.dirs + list(extra_dirs or []):
                dp = Path(d)
                if dp.is_dir() and any((dp / m).exists() for m in SERVER_MARKERS[s.name]) and (s.name != "ComfyUI" or (dp / "comfy").exists()):
                    path, src, status = str(dp), "каталог проекта", "DETECTED"
                    break
        if not status:
            cfg = next((c for c in s.config_dirs if Path(c).is_dir()), None)
            if cfg:
                path, src, status = cfg, "конфигурационный каталог", "CONFIG_ONLY"   # config seen, program not proven present
        if not status:
            continue
        launchable = bool(exe) and s.kind in ("CLI", "GUI", "Server")
        out.append({"name": s.name, "version": _version(exe, s.version_arg) if (exe and read_versions) else None,
                    "path": path, "kind": s.kind, "purpose": s.purpose, "source": src, "status": status, "launchable": launchable})
    for lib in PY_LIBS:
        try:
            out.append({"name": f"Python: {lib}", "version": metadata.version(lib.replace("_", "-")), "path": sys.prefix, "kind": "Library",
                        "purpose": "Python-библиотека (только окружение NEXUS DESK)", "source": "pip metadata", "status": "DETECTED", "launchable": False})
        except metadata.PackageNotFoundError:
            continue
    return out


# ---------------- models
QUANT_RE = re.compile(r"(?<![A-Za-z0-9])((?:IQ|Q)\d(?:_[A-Z0-9]+)*|F16|F32|BF16|FP16)(?![A-Za-z0-9])", re.I)
SHARD_RE = re.compile(r"-\d{5}-of-\d{5}")
EXT_FORMAT = {".gguf": "GGUF", ".safetensors": "Safetensors", ".onnx": "ONNX", ".pt": "PyTorch", ".pth": "PyTorch"}


def default_model_dirs() -> list[str]:
    cands = [HOME / ".lmstudio" / "models", HOME / ".cache" / "lm-studio" / "models", HOME / ".cache" / "huggingface" / "hub",
             HOME / ".cache" / "gpt4all", Path(os.path.expandvars(r"%LOCALAPPDATA%\nomic.ai\GPT4All"))]
    return [str(c) for c in cands if c.is_dir()]


def ollama_models(root: Path | None = None) -> list[dict]:
    root = root or HOME / ".ollama" / "models"
    man = root / "manifests"
    out = []
    if not man.is_dir():
        return out
    for f in man.rglob("*"):
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            layers = data.get("layers", [])
        except (OSError, ValueError):
            continue
        parts = f.relative_to(man).parts
        name = f"{parts[-2]}:{parts[-1]}" if len(parts) >= 2 else f.name
        model = [l for l in layers if l.get("mediaType", "").endswith("model")]
        out.append({"name": name, "format": "GGUF (Ollama blob)", "size": sum(l.get("size", 0) for l in layers),
                    "path": str(f), "files": len(layers), "quant": None, "engine": "Ollama" if model else None})
    return out


def scan_models(dirs: list[str], max_files: int = 200000, cancel=None) -> list[dict]:
    models: dict[str, dict] = {}
    n = 0
    for d in dirs:
        for root, subdirs, files in os.walk(d):
            if cancel and cancel.is_set():
                return list(models.values())
            subdirs[:] = [s for s in subdirs if s not in (".git", "node_modules", "__pycache__")]
            for f in files:
                n += 1
                if n > max_files:
                    return list(models.values())
                ext = Path(f).suffix.lower()
                fmt = EXT_FORMAT.get(ext) or ("PyTorch" if f == "pytorch_model.bin" or re.match(r"pytorch_model-\d+-of-\d+\.bin", f) else None)
                if not fmt:
                    continue
                p = Path(root) / f
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                if fmt in ("Safetensors", "PyTorch") or SHARD_RE.search(f):
                    key = f"{root}|{fmt}"          # sharded model = one directory
                    name = Path(root).name if fmt != "GGUF" else SHARD_RE.sub("", p.stem)
                else:
                    key, name = str(p), p.stem
                m = models.setdefault(key, {"name": name, "format": fmt, "size": 0, "path": key.split("|")[0] if "|" in key else key, "files": 0,
                                            "quant": None, "engine": None})
                m["size"] += size
                m["files"] += 1
                if fmt == "GGUF":
                    q = QUANT_RE.search(f)
                    m["quant"] = (q.group(1).upper() + " (по имени файла)") if q else None
                    m["engine"] = "llama.cpp-совместимый (формат GGUF)"
                elif fmt == "ONNX":
                    m["engine"] = "onnxruntime-совместимый (формат ONNX)"
    return list(models.values())


# ---------------- resource monitor
AI_PROC_NAMES = ("ollama", "llama-server", "llama-cli", "lm studio", "lms", "koboldcpp", "gpt4all", "comfyui", "qwen")
AI_CMD_HINTS = ("comfy", "stable-diffusion-webui", "webui.py", "llama_cpp", "vllm", "koboldcpp", "ollama")


def ai_processes(procs: list[dict], gpu_mem: dict[int, float] | None = None) -> list[dict]:
    """procs: rows from ProcessTable.snapshot(). Matches by executable name or (for python) command line."""
    gpu_mem = gpu_mem or {}
    out = []
    for r in procs:
        low = r["name"].lower()
        match = any(k in low for k in AI_PROC_NAMES)
        if not match and low.startswith("python"):
            try:
                cmd = " ".join(psutil.Process(r["pid"]).cmdline()).lower()
                match = any(h in cmd for h in AI_CMD_HINTS)
            except (psutil.Error, OSError):
                pass
        if match:
            out.append({**r, "vram_mb": gpu_mem.get(r["pid"])})
    return out
