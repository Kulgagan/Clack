"""The start of the system prompt, prefilled once and kept on disk between launches (MLX only).

L1 takes 10 to 15 s to prefill on the 9B. The part before the user's memory holds no user data and
only changes with the model, the prompt files and a few settings, so MLXEngine keeps its prefilled
cache in memory for the next conversation and here, in cache/prefix-<id>.safetensors, for the next
launch. A file is used only if it was made by this format, these MLX versions and these exact model
files, for exactly the same tokens.

Calls: mlx.core (save_safetensors, load, array, eval), mlx_vlm (its version), hashlib, os.
Needs: the model folder and the cache folder (runtime.ModelManager sets MLXEngine.prefix_dir), and the
    language model's make_cache for the layer layout. Every function runs on the MLX worker thread.
Used by: llm/mlx_engine.py (open_conversation and its kept prefixes).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FORMAT = 1  # bump when the on-disk prompt cache layout changes


@dataclass
class Prefix:
    """The start of an earlier conversation that a new one can begin from instead of prefilling it
    again: its token keys, next M-RoPE position and cache layers (as in mlx_engine._Checkpoint.layers).

    Calls: nothing. Needs: nothing.
    """

    keys: list[Any]
    next_pos: int
    layers: list[Any]


def is_kv(c) -> bool:
    """Is this cache layer a KV cache (keys, values, offset) rather than a recurrent state? Calls: nothing."""
    return hasattr(c, "offset") and hasattr(c, "keys")


def signature(model_path: str) -> str:
    """What a kept prefix on disk depends on: this format, MLX versions, the model's files.
    Calls: os.stat. Needs: the model folder."""
    import mlx_vlm

    try:
        import importlib.metadata as md

        mlx_v = md.version("mlx")
    except Exception:  # noqa: BLE001
        mlx_v = "?"
    path = os.path.expanduser(model_path)
    files = []
    for name in sorted(os.listdir(path)):
        if name.endswith((".safetensors", ".json", ".jinja")):
            s = os.stat(os.path.join(path, name))
            files.append(f"{name}:{s.st_size}:{s.st_mtime_ns}")
    return "|".join([str(FORMAT), mlx_v, getattr(mlx_vlm, "__version__", "?"), path] + files)


def file_for(prefix_dir, model_path: str, name: str = "") -> Path:
    """The file for this model's kept stable prefix; name: another prompt than the talk one ("act"). Calls: hashlib. Needs: prefix_dir."""
    import hashlib

    h = hashlib.sha1(str(model_path).encode()).hexdigest()[:12]
    return Path(prefix_dir) / f"prefix-{f'{name}-' if name else ''}{h}.safetensors"


def save(pre: Prefix, prefix_dir, model_path: str, name: str = "") -> None:
    """Write the stable prefix to disk (atomically) so the next launch skips its prefill. Errors
    are logged and ignored. Calls: mlx.core.save_safetensors, signature, file_for. Needs: runs on
    the MLX worker; only the system prompt's stable part (token ids, no user data)."""
    import mlx.core as mx

    try:
        arrays = {"keys": mx.array(pre.keys, dtype=mx.int32)}
        meta = {"signature": signature(model_path), "next_pos": str(pre.next_pos), "layers": str(len(pre.layers))}
        for i, saved in enumerate(pre.layers):
            if saved[0] == "kv":
                _, k, v, off = saved
                meta[f"{i}.off"] = str(off)
                if k is not None:
                    arrays[f"{i}.k"], arrays[f"{i}.v"] = k[..., :off, :], v[..., :off, :]
            else:
                for j, a in enumerate(saved[1]):
                    if a is not None:
                        arrays[f"{i}.a{j}"] = a
        path = file_for(prefix_dir, model_path, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.stem + ".tmp.safetensors")
        mx.save_safetensors(str(tmp), arrays, metadata=meta)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        log.warning("could not save the prompt cache", exc_info=True)


def load(want: list[Any], prefix_dir, model_path: str, make_cache, name: str = "") -> Prefix | None:
    """The stable prefix kept by an earlier launch, if it is for this model and these exact tokens;
    else None. A missing or stale file is ignored, and a broken one removed.
    Calls: mlx.core.load / eval, signature, file_for, make_cache (the language model's, for its layer
    layout). Needs: runs on the MLX worker."""
    import mlx.core as mx

    path = file_for(prefix_dir, model_path, name)
    if not path.exists():
        return None
    try:
        arrays, meta = mx.load(str(path), return_metadata=True)
        if meta.get("signature") != signature(model_path):
            return None
        keys = arrays["keys"].tolist()
        if keys != list(want):
            return None
        fresh = make_cache()
        if int(meta["layers"]) != len(fresh):
            return None
        layers = []
        for i, c in enumerate(fresh):
            if is_kv(c):
                layers.append(("kv", arrays.get(f"{i}.k"), arrays.get(f"{i}.v"), int(meta[f"{i}.off"])))
            else:
                layers.append(("arr", [arrays.get(f"{i}.a{j}") for j in range(len(c.cache))]))
        mx.eval([a for a in arrays.values()])
        log.info("prompt cache loaded (%d tokens)", len(keys))
        return Prefix(keys, int(meta["next_pos"]), layers)
    except Exception:  # noqa: BLE001
        log.warning("prompt cache unreadable, removing it", exc_info=True)
        try:
            path.unlink()
        except OSError:
            pass
        return None
