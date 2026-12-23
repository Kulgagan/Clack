"""User settings in ~/Library/Application Support/Clack/settings.toml (BUILD.md 18.2).

Holds the defaults, loads and merges the user's file, writes changes atomically
and notifies listeners so settings apply without a restart.

A value of the wrong kind (speed = "fast", a hand-edited color) counts as its default; a file that is no TOML at all is kept as
settings.toml.damaged. Neither may keep Clack from starting.

Calls: tomllib (read), a small TOML writer in this file, files (write_text, set_aside).
Needs: CLACK_HOME overrides the data folder.
Used by: server.Brain (owns the Settings instance), runtime.py, turn.py,
    dictation/flow.py, home_api.py (reads DEFAULTS and edits values).
"""

from __future__ import annotations

import copy
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any, Callable

from . import files

DEFAULTS: dict[str, Any] = {
    "hotkeys": {"talk": "ctrl+option", "dictate": "fn+ctrl", "typed": "ctrl ctrl", "home": "ctrl+cmd+a"},
    # Clack's color: the buddy pointer, its glow, and the marks it draws on screen.
    "buddy": {"color": "#FF5A36"},
    "voice": {"tts_enabled": True, "voice": "af_heart", "speed": 1.0, "captions": True},
    "dictation": {"cleanup": True, "language": "en"},
    "pointing": {"zoom": True, "ax_in_prompt": False, "snap": True, "ground": True},
    "visuals": {"models_3d": False},  # False: quick 2D diagrams; True: the old 3D models (about 2 min each)
    "conversation": {"idle_reset_min": 10, "history_turns": 20},
    # Doing things on the Mac in a talk reply (actions.py): open apps, read the calendar, click and type.
    # What it must ask about first is not a setting (guard.py).
    "actions": {"enabled": True},
    "debug": {"save_captures": False, "log_level": "info"},
}

_HEX_COLOR = re.compile(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def normalize_hex_color(value: Any) -> str:
    """Return a color as "#RRGGBB" in upper case. Accepts "#rgb", "#rrggbb", or either without "#".

    Calls: nothing. Needs: nothing from other files.
    Raises ValueError for anything else, so a bad value never reaches the shell.
    """
    m = _HEX_COLOR.fullmatch(str(value).strip())
    if not m:
        raise ValueError(f"not a hex color: {value!r}")
    digits = m.group(1)
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    return "#" + digits.upper()


# Keys whose values are checked before they are saved. Each check returns the clean value or raises ValueError.
VALIDATORS: dict[str, Callable[[Any], Any]] = {"buddy.color": normalize_hex_color}


def app_support_dir() -> Path:
    """Return (and create) Clack's data folder.

    Calls: nothing from other files. Needs: CLACK_HOME if set, else
        ~/Library/Application Support/Clack (macOS location).
    """
    env = os.environ.get("CLACK_HOME")
    p = Path(env) if env else Path.home() / "Library" / "Application Support" / "Clack"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _toml_value(v: Any) -> str:
    """Serialize one value (bool, number, string, list, inline table) as TOML.

    Calls: json.dumps for strings. Needs: nothing from other files.
    """
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"cannot write {type(v)} to TOML")


def dumps_toml(data: dict[str, Any]) -> str:
    """Write a two-level settings dict as TOML: top-level keys first, then [sections].

    Calls: _toml_value. Needs: nothing from other files.
    """
    lines = []
    for k, v in data.items():
        if not isinstance(v, dict):
            lines.append(f"{k} = {_toml_value(v)}")
    for k, v in data.items():
        if isinstance(v, dict):
            lines.append(f"\n[{k}]")
            for kk, vv in v.items():
                lines.append(f"{kk} = {_toml_value(vv)}")
    return "\n".join(lines).strip() + "\n"


def _merge(base: dict, over: dict) -> dict:
    """Deep-merge `over` onto a copy of `base` (used to fill missing keys with defaults).

    Calls: copy.deepcopy. Needs: nothing from other files.
    """
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Settings:
    """Dotted-key access ("voice.speed") to the settings file, with change listeners.

    Calls: tomllib, dumps_toml. Needs: a writable data folder (app_support_dir).
    """

    def __init__(self, path: Path | None = None) -> None:
        """Load settings.toml merged over DEFAULTS, or create it with the defaults.

        Calls: app_support_dir, _merge, _clean, save, files.set_aside. Needs: nothing else.
        """
        self.path = path or app_support_dir() / "settings.toml"
        self.data = copy.deepcopy(DEFAULTS)
        self._listeners: list[Callable[[str, Any], None]] = []
        if self.path.exists():
            try:
                self.data = _merge(DEFAULTS, tomllib.loads(files.read_text(self.path)))
            except tomllib.TOMLDecodeError:
                files.set_aside(self.path)
            for section, values in DEFAULTS.items():
                if not isinstance(self.data.get(section), dict):
                    self.data[section] = copy.deepcopy(values)
                for name in values:
                    key = f"{section}.{name}"
                    try:
                        self._put(key, self._clean(key, self.get(key)))
                    except (ValueError, TypeError):
                        self._put(key, self._default_for(key))
        if not self.path.exists():
            try:
                self.save()
            except OSError:
                pass  # a full disk: the defaults work without a file

    def get(self, key: str, default: Any = None) -> Any:
        """Read a dotted key such as "pointing.snap", or `default` if missing.

        Calls: nothing. Needs: nothing from other files.
        """
        cur: Any = self.data
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def _default_for(self, key: str) -> Any:
        """Look up a dotted key in DEFAULTS (used to coerce types in `set`).

        Calls: nothing. Needs: nothing from other files.
        """
        cur: Any = DEFAULTS
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return None
            cur = cur[part]
        return cur

    def _put(self, key: str, value: Any) -> None:
        """Store a value at a dotted key, creating sections as needed (no save, no listeners).

        Calls: nothing. Needs: nothing from other files.
        """
        parts = key.split(".")
        cur = self.data
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value

    def _clean(self, key: str, value: Any) -> Any:
        """A value as the kind its default is, and past its own check. Raises ValueError (or TypeError) for one that cannot be.
        Calls: _default_for, VALIDATORS."""
        default = self._default_for(key)
        if isinstance(default, bool):
            value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int):
            value = int(value)
        elif isinstance(default, float):
            value = float(value)
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError(f"{key} is not a number")
        elif isinstance(default, str) and not isinstance(value, str):
            raise ValueError(f"{key} is not text")
        return VALIDATORS[key](value) if key in VALIDATORS else value

    def set(self, key: str, value: Any, save: bool = True) -> Any:
        """Set a dotted key, coercing to the default's type, save, and notify listeners.

        Calls: _clean, _put, save, every on_change listener (server.py pushes
            shell-side settings and changes the voice from there).
        Needs: nothing from other files. Raises ValueError (and changes nothing) for a value
            that fails its check, such as a buddy.color that is not a hex color.
        """
        try:
            value = self._clean(key, value)
        except TypeError as exc:
            raise ValueError(f"{key} cannot be that") from exc
        self._put(key, value)
        if save:
            self.save()
        for fn in list(self._listeners):
            fn(key, value)
        return value

    def on_change(self, fn: Callable[[str, Any], None]) -> None:
        """Register a callback fn(key, value) run after every `set`.

        Calls: nothing. Needs: nothing; server.Brain registers its handler here.
        """
        self._listeners.append(fn)

    def save(self) -> None:
        """Write settings.toml as one step. Raises OSError when the disk is full. Calls: dumps_toml, files.write_text."""
        files.write_text(self.path, dumps_toml(self.data))
