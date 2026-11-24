"""Model profiles from config/models.toml (BUILD.md 3, 18.1).

Parses the [profiles.*] (role -> model key) and [models.*] (how to run each
model) tables, and applies the per-role sampling overrides.

Calls: tomllib.
Needs: config/models.toml at the repo root, or the file named by SIDEKICK_MODELS_TOML.
Used by: runtime.ModelManager (which model serves which role, sampling),
    llm/factory.py (ModelSpec), turn.py and vision/snap.py (coord format, image size).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROLES = ("talk", "scene3d", "cleanup", "summary", "agent")
REPO_ROOT = Path(__file__).resolve().parents[3]


def default_models_path() -> Path:
    """Path of models.toml: SIDEKICK_MODELS_TOML if set, else <repo>/config/models.toml.

    Calls: nothing. Needs: the repo layout (this file lives in brain/sidekick_brain/llm/).
    """
    env = os.environ.get("SIDEKICK_MODELS_TOML")
    if env:
        return Path(env)
    return REPO_ROOT / "config" / "models.toml"


@dataclass
class ModelSpec:
    """One [models.<key>] table: engine, location, vision/coordinate facts, sampling.

    Calls: nothing. Needs: values from config/models.toml (unknown keys stay in `raw`).
    """

    key: str
    engine: str
    path: str | None = None
    base_url: str | None = None
    model_name: str | None = None
    runtime: str = "external"
    managed_cmd: str | None = None
    vision: bool = False
    coord_format: str = "norm1000"
    image_multiple: int = 32
    max_image_side: int = 1280
    context: int = 16384
    disable_thinking: dict[str, Any] = field(default_factory=dict)
    sampling: dict[str, Any] = field(default_factory=dict)
    supports_json_schema: bool = False
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def resolved_coord_format(self) -> str:
        """Coordinate format to use; "auto" falls back to norm1000 (the measured default).

        Calls: nothing. Needs: nothing.
        """
        return "norm1000" if self.coord_format in ("auto", "", None) else self.coord_format


@dataclass
class ModelsConfig:
    """All profiles and model specs from models.toml.

    Calls: nothing. Needs: load_models_config to fill it.
    """

    profiles: dict[str, dict[str, str]]
    models: dict[str, ModelSpec]

    def role_model(self, profile: str, role: str) -> ModelSpec:
        """The ModelSpec serving `role` in `profile` (e.g. balanced/talk -> qwen3_5_9b).

        Calls: nothing. Needs: the profile and role to exist in models.toml.
        """
        return self.models[self.profiles[profile][role]]

    def profile_models(self, profile: str) -> set[str]:
        """Distinct model keys a profile uses (what has to be loaded).

        Calls: nothing. Needs: nothing.
        """
        return set(self.profiles[profile].values())


def load_models_config(path: Path | None = None) -> ModelsConfig:
    """Read models.toml into a ModelsConfig.

    Calls: default_models_path, tomllib.loads. Needs: a valid models.toml.
    """
    path = path or default_models_path()
    data = tomllib.loads(Path(path).read_text())
    models = {}
    for key, raw in data.get("models", {}).items():
        known = {k: v for k, v in raw.items() if k in ModelSpec.__dataclass_fields__ and k not in ("key", "raw")}
        models[key] = ModelSpec(key=key, raw=raw, **known)
    return ModelsConfig(profiles=data.get("profiles", {}), models=models)


def sampling_for_role(spec: ModelSpec, role: str) -> dict[str, Any]:
    """Model-card sampling with the doc's per-role overrides (BUILD.md 3.2).

    talk: talk_presence_penalty; scene3d: temperature 0.4, presence 0;
    cleanup: temperature 0.2, presence 0.

    Calls: nothing. Needs: the spec's sampling table and raw extras from models.toml.
    """
    s = dict(spec.sampling)
    if role == "talk" and "talk_presence_penalty" in spec.raw:
        s["presence_penalty"] = float(spec.raw["talk_presence_penalty"])
    if role in ("scene3d", "cleanup"):
        s["presence_penalty"] = 0.0
    if role == "scene3d":
        s["temperature"] = 0.4
    if role == "cleanup":
        s["temperature"] = 0.2
    return s
