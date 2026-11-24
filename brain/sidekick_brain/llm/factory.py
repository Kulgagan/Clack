"""Build Engine instances from ModelSpecs."""

from __future__ import annotations

from ..mlx_worker import MLXWorker
from .profiles import ModelSpec


def make_engine(spec: ModelSpec, worker: MLXWorker | None = None):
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
