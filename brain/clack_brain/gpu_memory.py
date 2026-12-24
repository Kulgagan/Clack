"""Keeps the GPU memory Clack holds small.

MLX does not give freed GPU memory back: it keeps it to use again, up to 24 GB on a 24 GB Mac. After a few turns that was
8 GB that nothing used, on top of the models. With a small limit replies are as fast (18.1 instead of 18.3 tokens a second)
and a screenshot is read about 6% slower. 100 MB is as fast as 300 (four rounds each, 2026-12-24).

Calls: mlx.core. Needs: nothing from other Clack files.
Used by: llm/mlx_engine.py, stt/parakeet.py, tts/kokoro.py (limit, before they load), runtime.ModelManager (trim).
"""

from __future__ import annotations

CACHE_BYTES = 100_000_000


def limit() -> None:
    """Cap the freed memory MLX keeps. Calls: mlx.core.set_cache_limit. Needs: nothing; safe to call again."""
    import mlx.core as mx

    mx.set_cache_limit(CACHE_BYTES)


def trim() -> None:
    """Give all of it back now (after loading or unloading). Calls: mlx.core.clear_cache. Needs: the MLX worker."""
    import mlx.core as mx

    mx.clear_cache()
