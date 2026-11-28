"""macOS memory facts used for profile switching (BUILD.md 2.3).

Reads total RAM, the kernel's memory pressure level, the GPU wired-memory limit
and swap, so Clack can refuse to load the 27B when the Mac is short on memory.
This file is macOS-specific (`sysctl`, `memory_pressure`).

Also the free disk space the way Finder counts it, for the check before models download.

Calls: the `sysctl` and `memory_pressure` command-line tools, psutil, CoreFoundation (ctypes).
Needs: nothing from other Clack files.
Used by: runtime.ModelManager.switch_profile (pressure check), home_api.py
    (memory status in Home > Settings), runtime.ModelManager.load_all (free_disk_bytes).
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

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


log = logging.getLogger(__name__)


def free_disk_bytes(path: str) -> int | None:
    """Free space on the volume holding `path`, as Finder counts it: "available for important usage",
    which includes space macOS frees on demand (local snapshots, evictable iCloud files). Plain
    statfs leaves that out and can read several GB low.

    Calls: _important_free (CoreFoundation), shutil.disk_usage as the fallback.
    Needs: nothing; a missing path is measured at its nearest existing parent. None if neither works.
    """
    p = Path(os.path.expanduser(path))
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return _important_free(str(p))
    except Exception:  # noqa: BLE001
        log.debug("important-usage capacity unavailable for %s", p, exc_info=True)
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def _important_free(path: str) -> int:
    """kCFURLVolumeAvailableCapacityForImportantUsageKey for a path (the NSURL resource value).

    Calls: CoreFoundation through ctypes. Needs: an existing path; raises OSError when unavailable.
    """
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
    cf.CFURLCopyResourcePropertyForKey.restype = ctypes.c_bool
    cf.CFURLCopyResourcePropertyForKey.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                   ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    cf.CFNumberGetValue.restype = ctypes.c_bool
    cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    key = ctypes.c_void_p.in_dll(cf, "kCFURLVolumeAvailableCapacityForImportantUsageKey")
    raw = path.encode()
    url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), True)
    if not url:
        raise OSError(f"no CFURL for {path}")
    try:
        value = ctypes.c_void_p()
        if not cf.CFURLCopyResourcePropertyForKey(url, key, ctypes.byref(value), None) or not value.value:
            raise OSError("capacity not available")
        out = ctypes.c_int64()
        ok = cf.CFNumberGetValue(value, 4, ctypes.byref(out))  # 4 = kCFNumberSInt64Type
        cf.CFRelease(value)
        if not ok:
            raise OSError("capacity is not a 64-bit number")
        return out.value
    finally:
        cf.CFRelease(url)
