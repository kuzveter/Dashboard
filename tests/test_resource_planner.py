"""Resource Planner (plan Task 3): GGUF metadata parse + honest VRAM/RAM estimates."""
import os
import struct

from nexus.modules.resource_planner import service as rp

import pytest


def _gguf_string(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def _kv(key: str, type_id: int, value_bytes: bytes) -> bytes:
    return _gguf_string(key) + struct.pack("<I", type_id) + value_bytes


def make_gguf(arch="llama", block_count=32, emb=4096, head_count=32, head_kv=8, key_length=128) -> bytes:
    kvs = [_kv("general.architecture", 8, _gguf_string(arch)),
           _kv(f"{arch}.block_count", 4, struct.pack("<I", block_count)),
           _kv(f"{arch}.embedding_length", 4, struct.pack("<I", emb)),
           _kv(f"{arch}.attention.head_count", 4, struct.pack("<I", head_count)),
           _kv(f"{arch}.attention.head_count_kv", 4, struct.pack("<I", head_kv)),
           _kv(f"{arch}.key_length", 4, struct.pack("<I", key_length))]
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs))
    for kv in kvs:
        data += kv
    return data


def test_parse_gguf_metadata(tmp_path):
    p = tmp_path / "model.gguf"
    p.write_bytes(make_gguf())
    meta = rp.parse_gguf_metadata(str(p))
    assert meta["architecture"] == "llama"
    assert meta["block_count"] == 32 and meta["embedding_length"] == 4096
    assert meta["head_count"] == 32 and meta["head_count_kv"] == 8 and meta["key_length"] == 128


def test_parse_gguf_head_kv_defaults_to_head_count(tmp_path):
    p = tmp_path / "m.gguf"
    p.write_bytes(_gguf_no_hkv())
    meta = rp.parse_gguf_metadata(str(p))
    assert meta["head_count_kv"] == meta["head_count"]


def _gguf_no_hkv() -> bytes:
    kvs = [_kv("general.architecture", 8, _gguf_string("llama")),
           _kv("llama.block_count", 4, struct.pack("<I", 32)),
           _kv("llama.embedding_length", 4, struct.pack("<I", 4096)),
           _kv("llama.attention.head_count", 4, struct.pack("<I", 32))]
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs))
    for kv in kvs:
        data += kv
    return data


def test_parse_not_gguf_returns_none(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"not a gguf file at all")
    assert rp.parse_gguf_metadata(str(p)) is None


def test_estimate_gguf_exact_kv(tmp_path):
    p = tmp_path / "model.gguf"
    p.write_bytes(make_gguf())
    model = {"name": "test", "format": "GGUF", "path": str(p), "size_bytes": 4_000_000_000, "quantization": "Q4"}
    res = rp.estimate(model, context=4096)
    assert res["status"] == "OK" and res["estimate"] is True
    # kv_per_token = 2 * 32 * 8 * 128 * 2 bytes = 131072 = 0.125 MB
    assert abs(res["kv_per_token_mb"] - 0.125) < 1e-6
    assert abs(res["kv_mb"] - 512.0) < 0.1          # 0.125 * 4096
    assert res["total_mb"] > res["weights_mb"] > 0
    assert "GGUF" in res["reason"]


def test_estimate_non_gguf_size_only(tmp_path):
    model = {"name": "st", "format": "Safetensors", "path": str(tmp_path / "m.safetensors"),
             "size_bytes": 1_000_000_000}
    res = rp.estimate(model)
    assert res["status"] == "OK" and res["kv_mb"] is None and res["estimate"] is True
    assert "не GGUF" in res["reason"]


def test_estimate_unknown_size():
    res = rp.estimate({"name": "x", "format": "GGUF", "path": "", "size_bytes": None})
    assert res["status"] == "UNKNOWN" and res["total_mb"] is None


def test_estimate_feasibility_with_hardware(tmp_path):
    p = tmp_path / "m.gguf"
    p.write_bytes(make_gguf())
    model = {"name": "t", "format": "GGUF", "path": str(p), "size_bytes": 4_000_000_000}
    res = rp.estimate(model, context=4096, gpu_total_mb=8192, ram_available_mb=16384)
    assert res["feasible_gpu"] is True and res["feasible_cpu"] is True


def test_no_division_by_zero(tmp_path):
    p = tmp_path / "bad.gguf"
    p.write_bytes(make_gguf(head_count=0))
    assert rp.parse_gguf_metadata(str(p)) is None      # hc=0 → None, без ZeroDivisionError
    p2 = tmp_path / "zero.gguf"
    p2.write_bytes(make_gguf(emb=0))
    assert rp.parse_gguf_metadata(str(p2)) is None


def test_parse_gguf_missing_embedding_length_no_crash(tmp_path):
    """Finding 3: head_count есть, embedding_length нет → None, без TypeError."""
    kvs = [_kv("general.architecture", 8, _gguf_string("llama")),
           _kv("llama.block_count", 4, struct.pack("<I", 32)),
           _kv("llama.attention.head_count", 4, struct.pack("<I", 32))]
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs))
    for kv in kvs:
        data += kv
    p = tmp_path / "noemb.gguf"
    p.write_bytes(data)
    assert rp.parse_gguf_metadata(str(p)) is None      # не падает, честно None


def test_estimate_gguf_missing_embedding_falls_back(tmp_path):
    """Finding 3: estimate с битым GGUF (нет embedding_length) → оценка по размеру, без краша."""
    kvs = [_kv("general.architecture", 8, _gguf_string("llama")),
           _kv("llama.attention.head_count", 4, struct.pack("<I", 32))]
    data = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs))
    for kv in kvs:
        data += kv
    p = tmp_path / "broken.gguf"
    p.write_bytes(data)
    res = rp.estimate({"name": "x", "format": "GGUF", "path": str(p), "size_bytes": 1_000_000_000})
    assert res["status"] == "OK" and res["kv_mb"] is None    # fallback по размеру
