"""Build Engine instances from ModelSpecs.

Picks the engine class from a model's `engine` field in config/models.toml:
"mlx" runs in-process on the Apple GPU, "openai_compat" talks HTTP to Ollama or
llama-server.

Calls: llm.mlx_engine.MLXEngine or llm.openai_compat.OpenAICompatEngine (imported lazily).
Needs: a ModelSpec from llm/profiles.py and, for MLX, the shared MLXWorker (mlx_worker.py).
Used by: runtime.ModelManager._load_model.
"""

from __future__ import annotations

from ..mlx_worker import MLXWorker
from .profiles import ModelSpec


def make_engine(spec: ModelSpec, worker: MLXWorker | None = None):
    """Create (but do not load) the engine for one model spec.

    Calls: MLXEngine(path, worker, name, context) or OpenAICompatEngine(base_url,
        model_name, name, supports_json_schema, managed_cmd).
    Needs: spec fields from config/models.toml; managed_cmd is used only when
        runtime = "managed". Raises ValueError for an unknown engine.
    """
    if spec.engine == "mlx":
        from .mlx_engine import MLXEngine

        return MLXEngine(spec.path, worker=worker, name=f"mlx:{spec.key}", context=spec.context)
    if spec.engine == "openai_compat":
        from .openai_compat import OpenAICompatEngine

        return OpenAICompatEngine(
            spec.base_url,
            spec.model_name,
            name=f"openai_compat:{spec.key}",
            supports_json_schema=spec.supports_json_schema,
            managed_cmd=spec.managed_cmd if spec.runtime == "managed" else None,
        )
    raise ValueError(f"unknown engine {spec.engine!r}")
