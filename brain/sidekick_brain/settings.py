"""User settings in ~/Library/Application Support/Sidekick/settings.toml (BUILD.md 18.2)."""

from __future__ import annotations

import copy
import json
import os
import tomllib
from pathlib import Path
from typing import Any, Callable

DEFAULTS: dict[str, Any] = {
    "profile": "balanced",
    "hotkeys": {"talk": "ctrl+option", "dictate": "fn+ctrl", "typed": "ctrl ctrl", "home": "ctrl+cmd+a"},
    "voice": {"tts_enabled": True, "voice": "af_heart", "speed": 1.0, "captions": True},
    "dictation": {"cleanup": True, "language": "en"},
    "pointing": {"zoom_refine": False, "ax_in_prompt": False, "snap": True, "ground": True},
    "conversation": {"idle_reset_min": 10, "history_turns": 20},
    "agents": {
        "enabled": False,
        "quality_when_idle": False,
        "allowed_folders": ["~/Sidekick"],
        "web_fetch": False,
        "mcp_servers": [],
    },
    "debug": {"save_captures": False, "log_level": "info"},
}


def app_support_dir() -> Path:
    env = os.environ.get("SIDEKICK_HOME")
    p = Path(env) if env else Path.home() / "Library" / "Application Support" / "Sidekick"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _toml_value(v: Any) -> str:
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
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or app_support_dir() / "settings.toml"
        self.data = copy.deepcopy(DEFAULTS)
        self._listeners: list[Callable[[str, Any], None]] = []
        if self.path.exists():
            try:
                self.data = _merge(DEFAULTS, tomllib.loads(self.path.read_text()))
            except tomllib.TOMLDecodeError:
                pass
        else:
            self.save()

    def get(self, key: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def _default_for(self, key: str) -> Any:
        cur: Any = DEFAULTS
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return None
            cur = cur[part]
        return cur

    def set(self, key: str, value: Any, save: bool = True) -> Any:
        default = self._default_for(key)
        if isinstance(default, bool):
            value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int) and not isinstance(default, bool):
            value = int(value)
        elif isinstance(default, float):
            value = float(value)
        parts = key.split(".")
        cur = self.data
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value
        if save:
            self.save()
        for fn in list(self._listeners):
            fn(key, value)
        return value

    def on_change(self, fn: Callable[[str, Any], None]) -> None:
        self._listeners.append(fn)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(dumps_toml(self.data))
        tmp.replace(self.path)
