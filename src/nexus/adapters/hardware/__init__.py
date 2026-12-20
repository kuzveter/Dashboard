"""Hardware adapter package (spec 2.0 §23 adapters/hardware)."""
from nexus.adapters.hardware.queries import (audio_endpoints, bios_board, cim, disk_drives,
                                             memory_modules, monitors, printers, smart_status)

__all__ = ["audio_endpoints", "bios_board", "cim", "disk_drives", "memory_modules", "monitors",
           "printers", "smart_status"]
