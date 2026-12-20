"""AI-engine resource probes (spec 2.0 §23). NVIDIA state comes from adapters/gpu.py
(nvidia-smi); compute-app VRAM usage identifies active AI engine processes."""
from nexus.adapters.gpu import read_compute_apps, read_gpus

__all__ = ["read_compute_apps", "read_gpus"]
