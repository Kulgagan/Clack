"""The table that turns tokens into numbers, read from the model's file instead of kept in memory.

The 9B has two such tables, one for what it reads and one for what it writes. Of the first, 0.57 GB, a step uses one row of
2 kB and a whole prompt a few MB, so the file is mapped and only those rows are read. The numbers are the same. What it costs:
a token has to be known before the next step is queued, 18.0 instead of 18.8 tokens a second (2026-12-24).

Calls: numpy (memmap), mlx.core. Needs: the model's safetensors files.
Used by: llm/mlx_engine.py (_load_sync).
"""

from __future__ import annotations

import json
import mmap
import struct
from pathlib import Path
from typing import Any

import numpy as np

_TYPES = {"U32": "<u4", "BF16": "<u2"}


def rows_in_file(folder: str, name: str) -> dict[str, np.ndarray] | None:
    """The weight, scales and biases of a quantized table as arrays that live in the file, or None if they are not there in the types
    known here. Calls: numpy.memmap."""
    found = {}
    for f in sorted(Path(folder).glob("*.safetensors")):
        with f.open("rb") as h:
            size = struct.unpack("<Q", h.read(8))[0]
            head = json.loads(h.read(size))
        for part in ("weight", "scales", "biases"):
            e = head.get(f"{name}.{part}")
            if e is not None and e["dtype"] in _TYPES:
                found[part] = np.memmap(f, _TYPES[e["dtype"]], "r", 8 + size + e["data_offsets"][0], tuple(e["shape"]))
                found[part]._mmap.madvise(mmap.MADV_RANDOM)  # one row here, one there: do not read ahead
    return found if len(found) == 3 and found["weight"].dtype == "<u4" and found["scales"].dtype == found["biases"].dtype == "<u2" else None


class WordTable:
    """Stands in for mlx.nn.QuantizedEmbedding. Calls: mlx.core.dequantize. Needs: rows_in_file."""

    def __init__(self, rows: dict[str, np.ndarray], group_size: int, bits: int) -> None:
        self.rows, self.group_size, self.bits = rows, group_size, bits

    def __call__(self, ids: Any) -> Any:
        """The numbers of these tokens. Waits for a token that is still being chosen. Calls: mlx.core.dequantize."""
        import mlx.core as mx

        at = np.array(ids)
        w, s, b = (mx.array(np.asarray(self.rows[k][at])) for k in ("weight", "scales", "biases"))
        return mx.dequantize(w, s.view(mx.bfloat16), b.view(mx.bfloat16), group_size=self.group_size, bits=self.bits)


def use_file(language_model: Any, folder: str, name: str = "language_model.model.embed_tokens") -> bool:
    """Let a model whose weights are not read yet take its input table from the file, if it has one of its own (a small model writes
    with the same table: it stays). Calls: rows_in_file."""
    import mlx.nn as nn

    table = language_model.model.embed_tokens
    if "lm_head" not in language_model or not isinstance(table, nn.QuantizedEmbedding) or getattr(table, "mode", "affine") != "affine":
        return False
    rows = rows_in_file(folder, name)
    if rows is None or rows["weight"].shape != tuple(table["weight"].shape):
        return False
    language_model.model.embed_tokens = WordTable(rows, table.group_size, table.bits)
    return True
