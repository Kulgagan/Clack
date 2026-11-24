"""Model profiles from config/models.toml (BUILD.md 3, 18.1)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROLES = ("talk", "scene3d", "cleanup", "summary", "agent")
REPO_ROOT = Path(__file__).resolve().parents[3]


def default_models_path() -> Path:
    env = os.environ.get("SIDEKICK_MODELS_TOML")
    if env:
        return Path(env)
    return REPO_ROOT / "config" / "models.toml"


@dataclass
class ModelSpec:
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
        return "norm1000" if self.coord_format in ("auto", "", None) else self.coord_format


@dataclass
class ModelsConfig:
    profiles: dict[str, dict[str, str]]
    models: dict[str, ModelSpec]

    def role_model(self, profile: str, role: str) -> ModelSpec:
        return self.models[self.profiles[profile][role]]

    def profile_models(self, profile: str) -> set[str]:
        return set(self.profiles[profile].values())


def load_models_config(path: Path | None = None) -> ModelsConfig:
    path = path or default_models_path()
    data = tomllib.loads(Path(path).read_text())
    models = {}
    for key, raw in data.get("models", {}).items():
        known = {k: v for k, v in raw.items() if k in ModelSpec.__dataclass_fields__ and k not in ("key", "raw")}
        models[key] = ModelSpec(key=key, raw=raw, **known)
    return ModelsConfig(profiles=data.get("profiles", {}), models=models)


def sampling_for_role(spec: ModelSpec, role: str) -> dict[str, Any]:
    """Model-card sampling with the doc's per-role overrides (BUILD.md 3.2)."""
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
