"""Tool: device_health — device health monitoring (Phase 5, 3D.26).

Battery, storage and memory for this device, and — when a phone
is paired and connected — for the phone too. Readings come only
from platform APIs that exist; anything that cannot be read is
reported as unavailable, never invented or estimated.
"""

from __future__ import annotations

from ..android.link import get_link
from ..android.sync import DeviceControl
from ..pairing.health import collect_health
from .registry import Tool, register


def _describe_health(name: str, report) -> str:
    battery = report.battery
    storage = report.storage
    parts = [f"{name}: health {report.status}."]
    if battery is not None and battery.percent is not None:
        charging = "charging" if battery.charging else "not charging"
        parts.append(f"Battery {battery.percent}% ({charging}).")
    elif battery is not None:
        parts.append(f"Battery unavailable ({battery.reason}).")
    if storage is not None and storage.available:
        free_gb = storage.free_bytes / (1024 ** 3)
        parts.append(f"Storage {free_gb:.1f} GB free.")
    if report.memory is not None and report.memory.available:
        avail_gb = (report.memory.available_bytes or 0) / (1024 ** 3)
        parts.append(f"Memory {avail_gb:.1f} GB available.")
    return " ".join(parts)


def _device_health_handler(ctx, query):
    parts = [_describe_health("This device", collect_health("laptop"))]
    link = get_link(ctx)
    if link is not None and link.connected:
        reply = DeviceControl(link.channel).request("health")
        if reply.get("ok"):
            from ..pairing.health import DeviceHealthReport

            try:
                phone = DeviceHealthReport.from_dict(reply["health"])
                parts.append(_describe_health("Your phone", phone))
            except (KeyError, TypeError):
                parts.append("Your phone's health report was malformed.")
        else:
            parts.append(
                f"Your phone's health could not be read: {reply.get('error')}")
    else:
        parts.append("No phone is paired and connected, so no phone health.")
    ctx.say(" ".join(parts))


TOOL = register(
    Tool(
        name="device_health",
        description="Device health monitoring: battery, storage, memory, this device and the paired phone",
        keywords=("device health", "phone health status", "battery status",
                  "how is my phone doing", "phone ki battery"),
        examples=("device health",),
        permissions=("read", "network"),
        handler=_device_health_handler,
    )
)

__all__ = ["TOOL"]
