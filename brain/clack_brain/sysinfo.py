"""macOS memory facts used for profile switching (BUILD.md 2.3).

Reads total RAM, the kernel's memory pressure level, the GPU wired-memory limit
and swap, so Sidekick can refuse to load the 27B when the Mac is short on memory.
This file is macOS-specific (`sysctl`, `memory_pressure`).

Calls: the `sysctl` and `memory_pressure` command-line tools, psutil.
Needs: nothing from other Sidekick files.
Used by: runtime.ModelManager.switch_profile (pressure check), home_api.py
    (memory status in Home > Settings).
"""

from __future__ import annotations

import re
import subprocess

import psutil

GB = 1024**3


def sysctl(name: str) -> str:
    """Return `sysctl -n <name>` as text, or "" if it fails.

    Calls: the macOS `sysctl` tool. Needs: nothing from other files.
    """
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def memsize_bytes() -> int:
    """Total physical RAM (hw.memsize), falling back to psutil.

    Calls: sysctl, psutil.virtual_memory. Needs: nothing from other files.
    """
    v = sysctl("hw.memsize")
    return int(v) if v.isdigit() else psutil.virtual_memory().total


def pressure_level() -> str:
    """'normal' | 'warn' | 'critical' from the kernel's memorystatus level.

    Calls: sysctl("kern.memorystatus_vm_pressure_level"). Needs: nothing from other files.
    """
    v = sysctl("kern.memorystatus_vm_pressure_level")
    return {"1": "normal", "2": "warn", "4": "critical"}.get(v, "normal")


def free_percent() -> float | None:
    """System-wide free memory percentage from `memory_pressure -Q`, or None.

    Calls: the macOS `memory_pressure` tool. Needs: nothing from other files.
    """
    try:
        out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"free percentage:\s*(\d+)%", out)
    return float(m.group(1)) if m else None


def wired_limit_mb() -> int:
    """Current GPU wired-memory limit in MB (0 = macOS default).

    Calls: sysctl("iogpu.wired_limit_mb"). Needs: nothing from other files.
    """
    v = sysctl("iogpu.wired_limit_mb")
    return int(v) if v.isdigit() else 0


def swap_used_bytes() -> int:
    """Bytes of swap in use. Calls: psutil.swap_memory. Needs: nothing from other files."""
    return psutil.swap_memory().used


def per_request_routing_allowed() -> bool:
    """True on Macs with at least 48 GB, where both big LLMs may be loaded at once.

    Calls: memsize_bytes. Needs: nothing from other files.
    """
    return memsize_bytes() >= 48 * GB


def snapshot() -> dict:
    """Memory status dict shown in Home > Settings.

    Calls: pressure_level, free_percent, swap_used_bytes, wired_limit_mb, psutil.
    Needs: nothing from other files.
    """
    vm = psutil.virtual_memory()
    return {
        "pressure": pressure_level(),
        "free_percent": free_percent(),
        "available_gb": round(vm.available / GB, 2),
        "used_gb": round((vm.total - vm.available) / GB, 2),
        "swap_used_gb": round(swap_used_bytes() / GB, 2),
        "wired_limit_mb": wired_limit_mb(),
    }
