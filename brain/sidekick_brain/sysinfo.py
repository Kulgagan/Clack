"""macOS memory facts used for profile switching (BUILD.md 2.3)."""

from __future__ import annotations

import re
import subprocess

import psutil

GB = 1024**3


def sysctl(name: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def memsize_bytes() -> int:
    v = sysctl("hw.memsize")
    return int(v) if v.isdigit() else psutil.virtual_memory().total


def pressure_level() -> str:
    """'normal' | 'warn' | 'critical' from the kernel's memorystatus level."""
    v = sysctl("kern.memorystatus_vm_pressure_level")
    return {"1": "normal", "2": "warn", "4": "critical"}.get(v, "normal")


def free_percent() -> float | None:
    try:
        out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"free percentage:\s*(\d+)%", out)
    return float(m.group(1)) if m else None


def wired_limit_mb() -> int:
    v = sysctl("iogpu.wired_limit_mb")
    return int(v) if v.isdigit() else 0


def swap_used_bytes() -> int:
    return psutil.swap_memory().used


def per_request_routing_allowed() -> bool:
    return memsize_bytes() >= 48 * GB


def snapshot() -> dict:
    vm = psutil.virtual_memory()
    return {
        "pressure": pressure_level(),
        "free_percent": free_percent(),
        "available_gb": round(vm.available / GB, 2),
        "used_gb": round((vm.total - vm.available) / GB, 2),
        "swap_used_gb": round(swap_used_bytes() / GB, 2),
        "wired_limit_mb": wired_limit_mb(),
    }
