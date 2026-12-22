"""Resource Planner (spec 3.0 §6.11; plan increment 5 Task 3) — estimates VRAM/RAM needs for
local AI models. ALL numbers are ESTIMATES (marked as such); no guaranteed-launch promises;
insufficient data → honest UNKNOWN. Models are never launched or downloaded here."""
import logging
import os
import struct

log = logging.getLogger("nexus.resource_planner")

_MB = 1024 * 1024

# GGUF metadata value types → (struct format, byte size)
_GGUF_SCALARS = {0: ("B", 1), 1: ("b", 1), 2: ("H", 2), 3: ("h", 2), 4: ("I", 4),
                 5: ("i", 4), 6: ("f", 4), 7: ("?", 1), 10: ("Q", 8), 11: ("q", 8), 12: ("d", 8)}
# caps against corrupt/hostile GGUF: deep nesting → RecursionError, huge arrays → memory (review cleanup).
# Array cap accommodates REAL tokenizer arrays (Llama 3 ~128k, Qwen 2.5 ~152k, Gemma ~262k tokens);
# a truncated/hostile file still fails at EOF (struct.error) regardless of the cap.
_GGUF_MAX_DEPTH = 4
_GGUF_MAX_ARRAY = 4_000_000


def _read_value(f, typ, depth=0):
    if depth > _GGUF_MAX_DEPTH:
        raise struct.error("gguf array nesting too deep")
    if typ == 8:                                   # string: uint64 len + bytes
        slen = struct.unpack("<Q", f.read(8))[0]
        if slen > _GGUF_MAX_ARRAY:
            raise struct.error("gguf string too large")
        return f.read(slen).decode("utf-8", errors="replace")
    if typ == 9:                                   # array: type + count + elements
        atyp = struct.unpack("<I", f.read(4))[0]
        alen = struct.unpack("<Q", f.read(8))[0]
        if alen > _GGUF_MAX_ARRAY:
            raise struct.error("gguf array too large")
        return [_read_value(f, atyp, depth + 1) for _ in range(alen)]
    if typ in _GGUF_SCALARS:
        fmt, size = _GGUF_SCALARS[typ]
        return struct.unpack("<" + fmt, f.read(size))[0]
    raise struct.error(f"unknown gguf type {typ}")


def parse_gguf_metadata(path: str):
    """Read the GGUF metadata KV section; return architecture-derived dims or None.
    None means: not GGUF / corrupt / missing required keys — caller falls back honestly."""
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                return None
            _version = struct.unpack("<I", f.read(4))[0]
            _tensor_count = struct.unpack("<Q", f.read(8))[0]
            kv_count = struct.unpack("<Q", f.read(8))[0]
            meta = {}
            for _ in range(kv_count):
                klen = struct.unpack("<Q", f.read(8))[0]
                key = f.read(klen).decode("utf-8", errors="replace")
                typ = struct.unpack("<I", f.read(4))[0]
                meta[key] = _read_value(f, typ)
    except (OSError, struct.error, RecursionError, MemoryError):
        return None

    arch = meta.get("general.architecture")
    if not arch:
        return None
    block = meta.get(f"{arch}.block_count")
    emb = meta.get(f"{arch}.embedding_length")
    hc = meta.get(f"{arch}.attention.head_count")
    hkv = meta.get(f"{arch}.attention.head_count_kv", hc)
    kl = meta.get(f"{arch}.key_length") or meta.get(f"{arch}.attention.key_length") \
        or (emb // hc if hc and emb else None)
    if not all([block, emb, hc, hkv, kl]):
        return None
    return {"architecture": arch, "block_count": block, "embedding_length": emb,
            "head_count": hc, "head_count_kv": hkv, "key_length": kl}


def feasibility(total_mb: float, gpu_total_mb=None, ram_available_mb=None) -> dict:
    constraints = []
    gpu = cpu = None
    if gpu_total_mb:
        gpu = total_mb <= gpu_total_mb * 0.9
        if not gpu:
            # передаётся суммарная VRAM (mem_total_mb), не свободная — формулировка «всего» (review cleanup)
            constraints.append(f"нужно ≈{total_mb:.0f} МБ VRAM, всего ≈{gpu_total_mb:.0f} МБ")
    else:
        constraints.append("данные VRAM недоступны — возможность GPU-запуска неизвестна")
    if ram_available_mb:
        cpu = total_mb <= ram_available_mb * 0.9
        if not cpu:
            constraints.append(f"нужно ≈{total_mb:.0f} МБ RAM, доступно ≈{ram_available_mb:.0f} МБ")
    else:
        constraints.append("данные RAM недоступны — возможность CPU-запуска неизвестна")
    return {"gpu": gpu, "cpu": cpu, "constraints": constraints}


def estimate(model: dict, context: int = 4096, batch: int = 1,
             kv_dtype_bytes: int = 2, overhead: float = 0.15,
             gpu_total_mb=None, ram_available_mb=None) -> dict:
    """Estimate VRAM/RAM for a model. weights = file size; KV cache from GGUF metadata when
    available, otherwise omitted with an honest reason. Everything is an estimate."""
    size = model.get("size_bytes")
    if not size:
        return {"status": "UNKNOWN", "estimate": False, "weights_mb": None, "kv_per_token_mb": None,
                "kv_mb": None, "total_mb": None, "feasible_gpu": None, "feasible_cpu": None,
                "constraints": ["размер модели неизвестен — оценка невозможна"],
                "reason": "нет размера файла"}

    weights_mb = size / _MB
    fmt = (model.get("format") or "").upper()
    path = model.get("path") or ""
    is_gguf = fmt == "GGUF" or path.lower().endswith(".gguf")

    meta = None
    if is_gguf and path and os.path.exists(path):
        meta = parse_gguf_metadata(path)

    kv_per_token_bytes = None
    if meta:
        kv_per_token_bytes = 2 * meta["block_count"] * meta["head_count_kv"] * meta["key_length"] * kv_dtype_bytes
        reason = "ОЦЕНКА: KV-кэш рассчитан из метаданных GGUF"
    elif is_gguf:
        reason = "ОЦЕНКА: метаданные GGUF недоступны — только размер файла, KV-кэш не рассчитан"
    else:
        reason = "ОЦЕНКА: формат не GGUF — только размер файла, KV-кэш не рассчитан"

    overhead_mb = weights_mb * overhead
    kv_mb = (kv_per_token_bytes * context * batch / _MB) if kv_per_token_bytes is not None else None
    total_mb = weights_mb + overhead_mb + (kv_mb or 0)
    feas = feasibility(total_mb, gpu_total_mb, ram_available_mb)

    return {"status": "OK", "estimate": True,
            "weights_mb": round(weights_mb, 1),
            "kv_per_token_mb": round(kv_per_token_bytes / _MB, 4) if kv_per_token_bytes is not None else None,
            "kv_mb": round(kv_mb, 1) if kv_mb is not None else None,
            "total_mb": round(total_mb, 1),
            "feasible_gpu": feas["gpu"], "feasible_cpu": feas["cpu"],
            "constraints": feas["constraints"], "reason": reason}
