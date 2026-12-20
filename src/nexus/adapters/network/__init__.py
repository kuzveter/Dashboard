"""Network adapter facade (spec 2.0 §23). Implementation: adapters/system.py."""
from nexus.adapters.system import (DiskIoSampler, NetSampler, active_interface, gateway_dns,
                                   interfaces, parse_default_gateway, parse_resolv)

__all__ = ["DiskIoSampler", "NetSampler", "active_interface", "gateway_dns", "interfaces",
           "parse_default_gateway", "parse_resolv"]
