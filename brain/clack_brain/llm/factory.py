"""Build Engine instances from ModelSpecs.

Picks the engine class from a model's `engine` field in config/models.toml:
"mlx" runs in-process on the Apple GPU (the only one).

Calls: llm.mlx_engine.MLXEngine (imported lazily).
Needs: a ModelSpec from llm/profiles.py and, for MLX, the shared MLXWorker (mlx_worker.py).
Used by: runtime.ModelManager._load_model.
"""

from __future__ import annotations

from ..mlx_worker import MLXWorker
from .profiles import ModelSpec


def make_engine(spec: ModelSpec, worker: MLXWorker | None = None):
    """Create (but do not load) the engine for one model spec.

    Calls: MLXEngine(path, worker, name, context, vision).
    Needs: spec fields from config/models.toml. Raises ValueError for an unknown engine.
    """
    if spec.engine == "mlx":
        from .mlx_engine import MLXEngine

        return MLXEngine(spec.path, worker=worker, name=f"mlx:{spec.key}", context=spec.context, vision=spec.vision)
    raise ValueError(f"unknown engine {spec.engine!r}")
