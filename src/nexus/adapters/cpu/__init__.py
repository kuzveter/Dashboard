"""CPU adapter facade (spec 2.0 §23). Implementation: adapters/system.py."""
from nexus.adapters.system import cpu_freq, cpu_name, cpu_static

__all__ = ["cpu_freq", "cpu_name", "cpu_static"]
