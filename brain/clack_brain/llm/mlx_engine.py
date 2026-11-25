"""In-process MLX engine with token-diff staged prefill (BUILD.md 7.4).

The engine keeps, per conversation, the list of tokens already in the model
cache. To process a prompt it renders the full chat template, finds the common
prefix with what is cached and feeds only the new tokens.

Qwen3.5 / Qwen3.8 are hybrid models: Gated DeltaNet layers carry a recurrent
state that cannot be trimmed to an arbitrary position. We therefore keep
checkpoints: a checkpoint stores the recurrent state arrays (small, fixed size)
and the KV offset of the full-attention layers. KV entries before the offset
are never rewritten, so restoring a checkpoint only resets offsets and swaps
the recurrent arrays back in. When the common prefix is shorter than the cache,
the engine restores the newest checkpoint at or before the divergence point.

M-RoPE: image tokens get 3-axis (t, h, w) positions. Positions for new tokens
are computed incrementally from the running `next_pos`, which mirrors
`get_rope_index` in mlx-vlm's qwen3_5 implementation. They are passed to the
language model explicitly, so staged prefill never re-derives them from a
partial sequence. The vision tower runs only for images whose tokens are new.

This is the main reason Clack is fast on Apple Silicon: the screenshot is
prefilled while the user is still talking, so only the transcript is new on release.

Calls: mlx_vlm.load (model + processor), mlx.core, mlx_lm.sample_utils.make_sampler,
    the model's vision tower and language model, the shared MLXWorker (every MLX
    call runs on its thread), llm.engine types and helpers.
Needs: a local MLX model folder (path from config/models.toml, e.g.
    ~/models/Qwen3.5-9B-mlx-4bit) and an Apple Silicon Mac.
Used by: llm/factory.make_engine; then turn.py (staged talk turns, fork for
    grounding), dictation/cleanup.py, scene3d/generate.py, memory/summarize.py and
    agents (complete / chat_tools).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import numpy as np

from ..mlx_worker import PRIO_BACKGROUND, PRIO_PREFILL, PRIO_TALK, MLXWorker, default_worker
from .engine import (
    ChatMessage,
    ConvHandle,
    Fragment,
    GenParams,
    GenStats,
    ImagePart,
    MarkId,
    TextPart,
    apply_fragment,
    full_messages,
)

log = logging.getLogger(__name__)

SENTINEL = "⁣SKSENTINEL⁣"
IMAGE_PAD = "<|image_pad|>"
VISION_END = "<|vision_end|>"
IM_START = "<|im_start|>"


class GenerationCancelled(Exception):
    """Raised inside prefill when the conversation's cancel flag is set. Calls: nothing. Needs: nothing."""

    pass


@dataclass
class _Checkpoint:
    """A restorable cache point: token count, next M-RoPE position, per-layer state.

    Calls: nothing. Needs: nothing.
    """

    n_tokens: int
    next_pos: int
    layers: list[Any]
    pinned: bool = False


@dataclass
class _ConvState:
    """Per-conversation model cache, cached token keys, checkpoints and cancel flag.

    Calls: nothing. Needs: nothing.
    """

    cache: list[Any]
    keys: list[Any] = field(default_factory=list)  # token id, or (image_key, j) for image tokens
    next_pos: int = 0
    checkpoints: list[_Checkpoint] = field(default_factory=list)
    cancel: threading.Event = field(default_factory=threading.Event)
    last_logits: Any = None  # logits after the last prefilled token
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


@dataclass
class _Prefix:
    """The start of an earlier conversation that a new one can begin from instead of prefilling it
    again: its token keys, next M-RoPE position and cache layers (as in _Checkpoint.layers).

    Calls: nothing. Needs: nothing.
    """

    keys: list[Any]
    next_pos: int
    layers: list[Any]


PREFIX_FORMAT = 1  # bump when the on-disk prompt cache layout changes


@dataclass
class _Rendered:
    """A tokenized prompt: token ids, diff keys, and where each image's tokens sit.

    Calls: nothing. Needs: nothing.
    """

    ids: list[int]
    keys: list[Any]
    image_runs: list[tuple[int, int, ImagePart]]  # (start, end, image) in token positions


class MLXEngine:
    """Qwen3.5 / Qwen3.8 vision-language model running in-process on MLX.

    Calls: mlx_vlm, mlx, MLXWorker. Needs: a model path and the shared worker.
    """

    supports_staged_prefill = True
    supports_json_schema = False

    def __init__(
        self,
        model_path: str,
        *,
        worker: MLXWorker | None = None,
        name: str = "mlx",
        prefill_chunk: int = 128,
        max_checkpoints: int = 6,
        context: int = 16384,
    ) -> None:
        """Store settings; nothing is loaded until `load`.

        Calls: default_worker if none given. Needs: model_path and context from models.toml
            (prefill_chunk 128 was chosen in Phase 0 so speech jobs can cut in).
        """
        self.name = name
        self.model_path = model_path
        self.worker = worker or default_worker()
        self.prefill_chunk = prefill_chunk
        self.max_checkpoints = max_checkpoints
        self.context = context
        self.model = None
        self.processor = None
        self.tokenizer = None
        self._vision_cache: OrderedDict[str, Any] = OrderedDict()
        self._image_info: OrderedDict[str, tuple[Any, tuple[int, int, int]]] = OrderedDict()
        self._complete_state: _ConvState | None = None
        self._complete_lock = asyncio.Lock()
        self.load_s: float | None = None
        self._prefixes: dict[str, _Prefix] = {}  # "stable" (system prompt before the memory) and "full" (all of L1)
        self.prefix_dir = None  # folder for the stable prefix between launches (set by runtime.ModelManager)

    # ------------------------------------------------------------------ loading
    async def load(self) -> None:
        """Load the model on the MLX worker. Calls: _load_sync. Needs: the model folder."""
        await self.worker.run(self._load_sync, PRIO_BACKGROUND)

    def _load_sync(self) -> None:
        """Blocking load: model, processor, tokenizer, image token id, end-of-turn token ids.

        Calls: mlx_vlm.load. Needs: the model folder on disk; runs on the MLX worker.
        """
        import os

        from mlx_vlm import load

        t = time.monotonic()
        path = os.path.expanduser(self.model_path)
        self.model, self.processor = load(path)
        self.tokenizer = getattr(self.processor, "tokenizer", self.processor)
        cfg = self.model.config
        self.image_token_id = int(getattr(cfg, "image_token_id", None) or getattr(cfg, "image_token_index"))
        self.merge_size = int(cfg.vision_config.spatial_merge_size)
        self.lm = self.model.language_model
        eos = set()
        for t_ in ("<|im_end|>", "<|endoftext|>"):
            tid = self.tokenizer.convert_tokens_to_ids(t_)
            if isinstance(tid, int) and tid >= 0:
                eos.add(tid)
        if getattr(self.tokenizer, "eos_token_id", None) is not None:
            eos.add(int(self.tokenizer.eos_token_id))
        self.eos_ids = eos
        image_processor = getattr(self.processor, "image_processor", None)
        if image_processor is not None:  # its first call sets itself up; do that now, not on the first screenshot
            try:
                from PIL import Image

                image_processor(images=[Image.new("RGB", (64, 64))], return_tensors="np")
            except Exception:  # noqa: BLE001
                log.debug("image processor warm-up failed", exc_info=True)
        self.load_s = time.monotonic() - t
        log.info("loaded %s in %.1fs", path, self.load_s)

    def unload(self) -> None:
        """Drop the model and caches and free MLX memory (must run on the MLX worker).

        Calls: gc.collect, mlx.core.clear_cache. Needs: called via worker.run (runtime.py).
        """
        import gc

        import mlx.core as mx

        self.model = self.processor = self.tokenizer = None
        self._vision_cache.clear()
        self._image_info.clear()
        self._complete_state = None
        self._prefixes.clear()
        gc.collect()
        mx.clear_cache()

    @property
    def loaded(self) -> bool:
        """True once the model is loaded. Calls: nothing. Needs: nothing."""
        return self.model is not None

    # ---------------------------------------------------------------- rendering
    def _hf_messages(self, messages: list[ChatMessage]) -> list[dict]:
        """Convert ChatMessages to the Hugging Face chat-template format (images as placeholders).

        Calls: nothing. Needs: nothing.
        """
        out = []
        for m in messages:
            if m.role == "assistant" and m.tool_calls:
                out.append({"role": "assistant", "content": m.text(), "tool_calls": [
                    {"function": {"name": c.name, "arguments": c.arguments}} for c in m.tool_calls]})
            elif isinstance(m.content, str):
                out.append({"role": m.role, "content": m.content})
            else:
                content = []
                for p in m.content:
                    if isinstance(p, ImagePart):
                        content.append({"type": "image"})
                    else:
                        content.append({"type": "text", "text": p.text})
                out.append({"role": m.role, "content": content})
        return out

    def _render_text(self, messages: list[ChatMessage], add_generation_prompt: bool, enable_thinking: bool = False,
                     tools: list[dict] | None = None) -> str:
        """Render messages (and optional tools) with the model's chat template as text.

        Calls: processor.apply_chat_template, _hf_messages. Needs: a loaded processor.
        """
        kw = {"tools": tools} if tools else {}
        return self.processor.apply_chat_template(
            self._hf_messages(messages),
            add_generation_prompt=add_generation_prompt,
            tokenize=False,
            enable_thinking=enable_thinking,
            **kw,
        )

    def _image_inputs(self, img: ImagePart) -> tuple[Any, tuple[int, int, int]]:
        """Pixel values and (t, h, w) grid for an image, cached for the last 6 images.

        Calls: processor.image_processor. Needs: a loaded processor.
        """
        hit = self._image_info.get(img.key)
        if hit is not None:
            self._image_info.move_to_end(img.key)
            return hit
        out = self.processor.image_processor(images=[img.pil], return_tensors="np")
        pv = out["pixel_values"]
        grid = tuple(int(x) for x in np.asarray(out["image_grid_thw"])[0])
        self._image_info[img.key] = (pv, grid)
        while len(self._image_info) > 6:
            self._image_info.popitem(last=False)
        return pv, grid

    def _n_image_tokens(self, img: ImagePart) -> int:
        """How many tokens an image takes after spatial merging. Calls: _image_inputs. Needs: nothing."""
        _, (t, h, w) = self._image_inputs(img)
        return t * h * w // (self.merge_size**2)

    def _tokenize(self, text: str, images: list[ImagePart]) -> _Rendered:
        """Tokenize rendered text, expanding each image placeholder into its image tokens.

        Image tokens get (image_key, j) diff keys so two same-size images never collide.

        Calls: tokenizer.encode, _n_image_tokens. Needs: a loaded tokenizer.
        """
        pieces = text.split(IMAGE_PAD)
        if len(pieces) - 1 != len(images):
            raise ValueError(f"template has {len(pieces) - 1} image slots but {len(images)} images given")
        ids: list[int] = []
        keys: list[Any] = []
        runs: list[tuple[int, int, ImagePart]] = []
        for i, piece in enumerate(pieces):
            if piece:
                tok = self.tokenizer.encode(piece, add_special_tokens=False)
                ids.extend(tok)
                keys.extend(tok)
            if i < len(images):
                img = images[i]
                n = self._n_image_tokens(img)
                start = len(ids)
                ids.extend([self.image_token_id] * n)
                keys.extend((img.key, j) for j in range(n))
                runs.append((start, start + n, img))
        return _Rendered(ids, keys, runs)

    @staticmethod
    def _images_in(messages: list[ChatMessage]) -> list[ImagePart]:
        """All images in message order. Calls: nothing. Needs: nothing."""
        return [p for m in messages for p in m.parts if isinstance(p, ImagePart)]

    def _render_warm(self, conv: ConvHandle) -> _Rendered:
        """Render the final-style prompt with a sentinel and cut at a stable boundary.

        Closed messages only: cut right before the last `<|im_start|>` (the next
        user turn). With open parts: cut right after the last `<|vision_end|>`
        inside the open message, or before its `<|im_start|>` if it has no image.

        Calls: _render_text, _images_in, _tokenize. Needs: nothing else.
        """
        msgs = list(conv.messages)
        msgs.append(ChatMessage("user", list(conv.open_parts) + [TextPart(SENTINEL)]))
        text = self._render_text(msgs, add_generation_prompt=False)
        s = text.index(SENTINEL)
        head = text[:s]
        last_user = head.rfind(IM_START)
        cut = last_user
        if conv.open_parts:
            ve = head.rfind(VISION_END)
            if ve > last_user:
                cut = ve + len(VISION_END)
        head = head[:cut]
        n_img = head.count(IMAGE_PAD)
        images = self._images_in(msgs)[:n_img]
        return self._tokenize(head, images)

    def _render_full(self, messages: list[ChatMessage], enable_thinking: bool = False, tools: list[dict] | None = None) -> _Rendered:
        """Render and tokenize the complete prompt with the generation prompt appended.

        Calls: _render_text, _tokenize, _images_in. Needs: nothing else.
        """
        text = self._render_text(messages, add_generation_prompt=True, enable_thinking=enable_thinking, tools=tools)
        return self._tokenize(text, self._images_in(messages))

    # --------------------------------------------------------------- cache ops
    def _new_state(self) -> _ConvState:
        """Fresh cache with a pinned checkpoint at position 0. Calls: lm.make_cache, _snapshot. Needs: a loaded model."""
        cache = self.lm.make_cache()
        st = _ConvState(cache=cache)
        st.checkpoints.append(self._snapshot(st, pinned=True))
        return st

    def _snapshot(self, st: _ConvState, pinned: bool = False) -> _Checkpoint:
        """Capture a checkpoint: KV layers by reference + offset, recurrent arrays by reference.

        Calls: nothing. Needs: nothing.
        """
        layers = []
        for c in st.cache:
            if hasattr(c, "offset") and hasattr(c, "keys"):
                layers.append(("kv", c.keys, c.values, c.offset))
            else:
                layers.append(("arr", list(c.cache)))
        return _Checkpoint(len(st.keys), st.next_pos, layers, pinned)

    def _restore(self, st: _ConvState, cp: _Checkpoint) -> None:
        """Roll the cache back to a checkpoint and drop later checkpoints. Calls: nothing. Needs: nothing."""
        for c, saved in zip(st.cache, cp.layers):
            if saved[0] == "kv":
                _, k, v, off = saved
                c.keys, c.values, c.offset = k, v, off
            else:
                c.cache = list(saved[1])
        del st.keys[cp.n_tokens :]
        st.next_pos = cp.next_pos
        st.last_logits = None
        st.checkpoints = [x for x in st.checkpoints if x.n_tokens <= cp.n_tokens]

    def _add_checkpoint(self, st: _ConvState, pinned: bool = False) -> _Checkpoint:
        """Add (or reuse) a checkpoint at the current end; evict the oldest unpinned beyond max_checkpoints.

        Calls: _snapshot. Needs: nothing.
        """
        for cp in st.checkpoints:
            if cp.n_tokens == len(st.keys):
                cp.pinned = cp.pinned or pinned
                return cp
        cp = self._snapshot(st, pinned)
        st.checkpoints.append(cp)
        st.checkpoints.sort(key=lambda x: x.n_tokens)
        # Drop the oldest unpinned checkpoints beyond the limit (keep position 0).
        while len(st.checkpoints) > self.max_checkpoints:
            victims = [x for x in st.checkpoints[1:-1] if not x.pinned]
            if not victims:
                break
            st.checkpoints.remove(victims[0])
        return cp

    def _unpin_all(self, st: _ConvState) -> None:
        """Unpin every checkpoint except position 0. Calls: nothing. Needs: nothing."""
        for cp in st.checkpoints[1:]:
            cp.pinned = False

    # ---------------------------------------------------------------- prefill
    def _segment_positions(self, nxt: int, r: _Rendered, start: int, end: int) -> np.ndarray:
        """M-RoPE positions for tokens [start, end), continuing from `nxt`.

        Mirrors get_rope_index: text tokens advance all three axes together; an
        image block gets (t, h, w) grid offsets added to the running position,
        and the next text position is the block maximum plus one.

        Calls: _image_inputs, numpy. Needs: nothing else.
        """
        pos = np.empty((3, end - start), dtype=np.int32)
        runs = {s: (e, img) for s, e, img in r.image_runs}
        i = start
        while i < end:
            if i in runs:
                e, img = runs[i]
                if e > end:
                    raise ValueError("prefill segment ends inside an image")
                _, (t, h, w) = self._image_inputs(img)
                gh, gw = h // self.merge_size, w // self.merge_size
                tt = np.repeat(np.arange(t), gh * gw)
                hh = np.tile(np.repeat(np.arange(gh), gw), t)
                ww = np.tile(np.arange(gw), t * gh)
                block = np.stack([tt, hh, ww]) + nxt
                pos[:, i - start : e - start] = block
                nxt = int(block.max()) + 1
                i = e
            else:
                pos[:, i - start] = nxt
                nxt += 1
                i += 1
        return pos

    def _vision_features(self, img: ImagePart):
        """Run the vision tower on an image (cached for the last 4). Returns (features, ms spent).

        Calls: _image_inputs, model.vision_tower, mlx.core. Needs: a loaded model.
        """
        import mlx.core as mx

        hit = self._vision_cache.get(img.key)
        if hit is not None:
            self._vision_cache.move_to_end(img.key)
            return hit, 0.0
        t = time.monotonic()
        pv, grid = self._image_inputs(img)
        dtype = self.model.vision_tower.patch_embed.proj.weight.dtype
        feats, *_ = self.model.vision_tower(mx.array(pv).astype(dtype), mx.array([list(grid)]))
        mx.eval(feats)
        self._vision_cache[img.key] = feats
        while len(self._vision_cache) > 4:
            self._vision_cache.popitem(last=False)
        return feats, (time.monotonic() - t) * 1000

    def _common_prefix(self, a: list[Any], b: list[Any]) -> int:
        """Length of the shared prefix of two key lists (compares in 256-token steps first).

        Calls: nothing. Needs: nothing.
        """
        n = min(len(a), len(b))
        i = 0
        step = 256
        while i + step <= n and a[i : i + step] == b[i : i + step]:
            i += step
        while i < n and a[i] == b[i]:
            i += 1
        return i

    def _prepare(self, st: _ConvState, r: _Rendered, upto: int | None = None, need_logits: bool = False) -> tuple[int, int]:
        """Roll back as needed so the cache is a prefix of r. Returns (start, end).

        Calls: _common_prefix, _restore. Needs: nothing else.
        """
        end = len(r.keys) if upto is None else upto
        p = self._common_prefix(st.keys, r.keys[:end])
        if need_logits and p >= end and (len(st.keys) != end or st.last_logits is None):
            p = end - 1  # recompute the last token to get fresh logits
        for s, e, _ in r.image_runs:  # never resume inside an image
            if s < p < e:
                p = s
        if p < len(st.keys):
            cp = max((c for c in st.checkpoints if c.n_tokens <= p), key=lambda c: c.n_tokens)
            self._restore(st, cp)
        return len(st.keys), end

    def _segment_inputs(self, st: _ConvState, r: _Rendered, start: int, end: int, stats: GenStats):
        """Embeddings (with vision features spliced in) and positions for [start, end).

        Calls: _segment_positions, lm.model.embed_tokens, _vision_features, mlx.core.
        Needs: nothing else; raises GenerationCancelled if cancelled.
        """
        import mlx.core as mx

        if st.cancel.is_set():
            raise GenerationCancelled()
        ids = r.ids[start:end]
        pos = self._segment_positions(st.next_pos, r, start, end)
        emb = self.lm.model.embed_tokens(mx.array(ids))
        pieces = []
        cur = 0
        for s, e, img in r.image_runs:
            if e <= start or s >= end:
                continue
            feats, vms = self._vision_features(img)
            stats.vision_ms += vms
            stats.image_tokens += e - s
            a, b = s - start, e - start
            if a > cur:
                pieces.append(emb[cur:a])
            pieces.append(feats.astype(emb.dtype))
            cur = b
        if pieces:
            if cur < len(ids):
                pieces.append(emb[cur:])
            emb = mx.concatenate(pieces, axis=0)
        mx.eval(emb)
        return emb, pos

    def _lm_chunk_sync(self, st: _ConvState, r: _Rendered, emb, pos: np.ndarray, start: int, a: int, b: int,
                       stats: GenStats, need_logits: bool):
        """Run the language model over segment-relative rows [a, b).

        Calls: the language model (self.lm) with explicit position ids, _cache_arrays, mlx.core.eval.
        Needs: embeddings and positions from _segment_inputs; runs on the MLX worker.
        """
        import mlx.core as mx

        if st.cancel.is_set():
            raise GenerationCancelled()
        t = time.monotonic()
        out = self.lm(
            mx.array([r.ids[start + a : start + b]]),
            inputs_embeds=emb[a:b][None],
            cache=st.cache,
            position_ids=mx.array(pos[:, a:b])[:, None, :],
            skip_logits=not need_logits,
            logits_to_keep=1,
        )
        logits = out.logits[:, -1, :] if need_logits else None
        mx.eval(self._cache_arrays(st) + ([logits] if logits is not None else []))
        stats.prefill_ms += (time.monotonic() - t) * 1000
        stats.prefill_tokens_new += b - a
        st.keys.extend(r.keys[start + a : start + b])
        st.next_pos = max(st.next_pos, int(pos[:, a:b].max()) + 1)
        st.last_logits = logits
        return logits

    @staticmethod
    def _cache_arrays(st: _ConvState) -> list[Any]:
        """Every array in the cache (to force evaluation). Calls: nothing. Needs: nothing."""
        arrs = []
        for c in st.cache:
            if hasattr(c, "offset") and hasattr(c, "keys"):
                if c.keys is not None:
                    arrs += [c.keys, c.values]
            else:
                arrs += [x for x in c.cache if x is not None]
        return arrs

    async def _prefill(self, st: _ConvState, r: _Rendered, stats: GenStats, prio: int, upto: int | None = None,
                       need_logits: bool = False):
        """Feed only the new tokens of r, in 128-token chunks queued on the MLX worker.

        Calls: _prepare, _segment_inputs, _lm_chunk_sync (each via MLXWorker.run).
        Needs: nothing else; returns the last logits when need_logits is set.
        """
        start, end = await self.worker.run(lambda: self._prepare(st, r, upto, need_logits), prio)
        stats.prefill_tokens_cached += start
        if start == end:
            return st.last_logits
        emb, pos = await self.worker.run(lambda: self._segment_inputs(st, r, start, end, stats), prio)
        n = end - start
        bounds = list(range(0, n, self.prefill_chunk)) + [n]
        logits = None
        for k in range(len(bounds) - 1):
            a, b = bounds[k], bounds[k + 1]
            last = k == len(bounds) - 2
            logits = await self.worker.run(
                lambda a=a, b=b, last=last: self._lm_chunk_sync(st, r, emb, pos, start, a, b, stats, need_logits and last),
                prio,
            )
        return logits

    # ------------------------------------------------------------- Engine API
    async def open_conversation(self, l1: list[ChatMessage], stable_prefix: str | None = None) -> ConvHandle:
        """Create a conversation and prefill L1 (pinned checkpoint at its end).

        L1 (about 1,800 tokens, 10 to 15 s to prefill on the 9B) is mostly the same from one conversation
        to the next, so a new conversation starts from a kept copy of an earlier one's cache instead:
        the whole L1 when it is unchanged (idle reset, new chat), or `stable_prefix`, the part of the
        system prompt before anything that changes (the user's memory), when only that changed. The
        stable part is also kept on disk (prefix_dir) for the next launch; it holds no user data. The
        prefill is always split where the stable part ends, so a fresh start and a kept start give
        the same cache.

        Calls: _render_warm, _stable_split, _load_prefix_file, _state_from_prefix, _prefill,
            _keep_prefix, _save_prefix_file, _add_checkpoint.
        Needs: L1 from prompt/builder.build_l1 (turn.py) and, optionally, builder.stable_prefix.
        """
        conv = ConvHandle(id=uuid.uuid4().hex[:12], messages=list(l1))
        r = await self.worker.run(lambda: self._render_warm(conv), PRIO_PREFILL)
        split = None
        if stable_prefix and l1 and l1[0].role == "system":
            split = await self.worker.run(lambda: self._stable_split(l1, stable_prefix, r), PRIO_PREFILL)
        if split is not None and "stable" not in self._prefixes and self.prefix_dir is not None:
            await self.worker.run(lambda: self._load_prefix_file(r.keys[:split]), PRIO_PREFILL)
        st = await self.worker.run(lambda: self._state_from_prefix(r.keys), PRIO_PREFILL)
        conv.private = st
        reused = len(st.keys)
        stats = GenStats()
        stable = None
        async with st.lock:
            if split is not None and len(st.keys) < split:
                await self._prefill(st, r, stats, PRIO_PREFILL, upto=split)
                stable = await self.worker.run(lambda: self._keep_prefix(st), PRIO_PREFILL)
                self._prefixes["stable"] = stable
            await self._prefill(st, r, stats, PRIO_PREFILL)
            await self.worker.run(lambda: self._add_checkpoint(st, pinned=True), PRIO_PREFILL)
            if st.keys:
                self._prefixes["full"] = await self.worker.run(lambda: self._keep_prefix(st), PRIO_PREFILL)
            conv.last_stats = stats
        if stable is not None and self.prefix_dir is not None:  # written once the conversation is ready, never waited for
            self.worker.submit(lambda: self._save_prefix_file(stable), PRIO_BACKGROUND)
        log.info("conversation opened: %d L1 tokens, %d reused, %d prefilled", len(st.keys), reused,
                 stats.prefill_tokens_new)
        return conv

    # ------------------------------------------------------ kept L1 prefixes
    def _stable_split(self, l1: list[ChatMessage], stable_prefix: str, r: _Rendered) -> int | None:
        """Token position where the stable part of the system prompt ends: the tokens L1 shares with
        a render of the system prompt cut at stable_prefix (the common prefix leaves out a token that
        would merge with what follows). None if there is no usable split.
        Calls: _render_warm. Needs: L1's rendered tokens r; runs on the MLX worker."""
        rs = self._render_warm(ConvHandle("split", [ChatMessage("system", stable_prefix)]))
        n = self._common_prefix(r.keys, rs.keys)
        return n if 0 < n < len(r.keys) and all(isinstance(k, int) for k in r.keys[:n]) else None

    def _keep_prefix(self, st: _ConvState) -> "_Prefix":
        """The cache as it is now, kept for later conversations. The layers are referenced, not copied:
        a conversation never rewrites the cache before the end of its L1, and the new one copies them.
        Calls: _snapshot. Needs: runs on the MLX worker."""
        return _Prefix(list(st.keys), st.next_pos, self._snapshot(st).layers)

    def _state_from_prefix(self, keys: list[Any]) -> _ConvState:
        """A new conversation cache starting from the longest kept prefix that `keys` begins with (the
        KV entries copied, as in fork), or an empty one. Calls: _new_state, lm.make_cache, _snapshot,
        mlx.core. Needs: runs on the MLX worker."""
        import mlx.core as mx

        best = None
        for p in self._prefixes.values():
            n = len(p.keys)
            if n <= len(keys) and (best is None or n > len(best.keys)) and keys[:n] == p.keys:
                best = p
        if best is None:
            return self._new_state()
        cache = self.lm.make_cache()
        arrays = []
        for c, saved in zip(cache, best.layers):
            if saved[0] == "kv":
                _, k, v, off = saved
                if k is not None:
                    c.keys, c.values = mx.array(k[..., :off, :]), mx.array(v[..., :off, :])
                    arrays += [c.keys, c.values]
                c.offset = off
            else:
                c.cache = list(saved[1])
                arrays += [a for a in c.cache if a is not None]
        mx.eval(arrays)
        st = _ConvState(cache=cache, keys=list(best.keys), next_pos=best.next_pos)
        empty = self._snapshot(_ConvState(cache=self.lm.make_cache()), pinned=True)  # position 0, as in _new_state
        st.checkpoints = [empty, self._snapshot(st)]
        return st

    def _prefix_signature(self) -> str:
        """What a kept prefix on disk depends on: this format, MLX versions, the model's files.
        Calls: os.stat. Needs: the model folder."""
        import os

        import mlx_vlm

        try:
            import importlib.metadata as md

            mlx_v = md.version("mlx")
        except Exception:  # noqa: BLE001
            mlx_v = "?"
        path = os.path.expanduser(self.model_path)
        files = []
        for name in sorted(os.listdir(path)):
            if name.endswith((".safetensors", ".json", ".jinja")):
                s = os.stat(os.path.join(path, name))
                files.append(f"{name}:{s.st_size}:{s.st_mtime_ns}")
        return "|".join([str(PREFIX_FORMAT), mlx_v, getattr(mlx_vlm, "__version__", "?"), path] + files)

    def _prefix_path(self):
        """The file for this model's kept stable prefix. Calls: hashlib. Needs: prefix_dir."""
        import hashlib
        from pathlib import Path

        h = hashlib.sha1(str(self.model_path).encode()).hexdigest()[:12]
        return Path(self.prefix_dir) / f"prefix-{h}.safetensors"

    def _save_prefix_file(self, pre: "_Prefix") -> None:
        """Write the stable prefix to disk (atomically) so the next launch skips its prefill. Errors
        are logged and ignored. Calls: mlx.core.save_safetensors, _prefix_signature. Needs: runs on
        the MLX worker; only the system prompt's stable part (token ids, no user data)."""
        import os

        import mlx.core as mx

        try:
            arrays = {"keys": mx.array(pre.keys, dtype=mx.int32)}
            meta = {"signature": self._prefix_signature(), "next_pos": str(pre.next_pos), "layers": str(len(pre.layers))}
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
            path = self._prefix_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.stem + ".tmp.safetensors")
            mx.save_safetensors(str(tmp), arrays, metadata=meta)
            os.replace(tmp, path)
        except Exception:  # noqa: BLE001
            log.warning("could not save the prompt cache", exc_info=True)

    def _load_prefix_file(self, want: list[Any]) -> None:
        """Load the stable prefix kept by an earlier launch, if it is for this model and these exact
        tokens. A missing, stale or broken file is ignored (and a broken one removed).
        Calls: mlx.core.load, _prefix_signature, lm.make_cache. Needs: runs on the MLX worker."""
        import mlx.core as mx

        path = self._prefix_path()
        if not path.exists():
            return
        try:
            arrays, meta = mx.load(str(path), return_metadata=True)
            if meta.get("signature") != self._prefix_signature():
                return
            keys = arrays["keys"].tolist()
            if keys != list(want):
                return
            fresh = self.lm.make_cache()
            if int(meta["layers"]) != len(fresh):
                return
            layers = []
            for i, c in enumerate(fresh):
                if hasattr(c, "offset") and hasattr(c, "keys"):
                    layers.append(("kv", arrays.get(f"{i}.k"), arrays.get(f"{i}.v"), int(meta[f"{i}.off"])))
                else:
                    layers.append(("arr", [arrays.get(f"{i}.a{j}") for j in range(len(c.cache))]))
            mx.eval([a for a in arrays.values()])
            self._prefixes["stable"] = _Prefix(keys, int(meta["next_pos"]), layers)
            log.info("prompt cache loaded (%d tokens)", len(keys))
        except Exception:  # noqa: BLE001
            log.warning("prompt cache unreadable, removing it", exc_info=True)
            try:
                path.unlink()
            except OSError:
                pass

    async def _warm(self, conv: ConvHandle, pin: bool = False, prio: int = PRIO_PREFILL) -> None:
        """Prefill everything up to the stable warm boundary and checkpoint there.

        Calls: _render_warm, _prefill, _add_checkpoint. Needs: nothing else.
        """
        st: _ConvState = conv.private
        async with st.lock:
            st.cancel.clear()  # only after any interrupted generation released the lock
            r = await self.worker.run(lambda: self._render_warm(conv), prio)
            stats = GenStats()
            await self._prefill(st, r, stats, prio)
            await self.worker.run(lambda: self._add_checkpoint(st, pinned=pin), prio)
            conv.last_stats = stats

    async def extend(self, conv: ConvHandle, fragment: Fragment) -> None:
        """Append a fragment and prefill it now (e.g. the screenshot while the user talks).

        Calls: llm.engine.apply_fragment, _warm. Needs: nothing else.
        """
        apply_fragment(conv, fragment)
        try:
            await self._warm(conv)
        except GenerationCancelled:
            log.debug("extend cancelled")

    async def prefill_ahead(self, conv: ConvHandle, parts: list[Any]) -> None:
        """Prefill text that the next generate() will add right after the open parts, without adding
        it to the conversation: the turn's screen line, known as soon as the screenshot is in, so on
        release only the transcript is new. Tokens at the end that could merge with whatever follows
        are left out. If the final prompt turns out different (a stroke crop goes in first), the token
        diff rolls back to the screenshot mark as usual, so this never changes what the model reads.

        Calls: _render_ahead, _prefill. Needs: open parts that end with an image (the screenshot).
        """
        st: _ConvState = conv.private
        async with st.lock:
            st.cancel.clear()
            r = await self.worker.run(lambda: self._render_ahead(st, conv, parts), PRIO_PREFILL)
            if r is None:
                return
            try:
                await self._prefill(st, r, GenStats(), PRIO_PREFILL)
            except GenerationCancelled:
                log.debug("prefill ahead cancelled")

    def _render_ahead(self, st: _ConvState, conv: ConvHandle, parts: list[Any]) -> _Rendered | None:
        """The conversation's tokens with `parts` appended to the open message, cut where the tokens no
        longer depend on what comes next (the common prefix of three different continuations). None
        unless the cache is exactly a prefix of it (nothing to roll back here).
        Calls: _render_text, _tokenize, _images_in, _common_prefix. Needs: runs on the MLX worker."""
        base = list(conv.open_parts) + list(parts)
        images = self._images_in(list(conv.messages)) + [p for p in base if isinstance(p, ImagePart)]
        rs = []
        for tail in ("", "\n[", " a"):
            text = self._render_text(list(conv.messages) + [ChatMessage("user", base + [TextPart(tail + SENTINEL)])],
                                     add_generation_prompt=False)
            head = text[: text.index(SENTINEL)]
            rs.append(self._tokenize(head, images[: head.count(IMAGE_PAD)]))
        n = min(self._common_prefix(rs[0].keys, r.keys) for r in rs[1:])
        r0 = rs[0]
        if n <= len(st.keys) or self._common_prefix(st.keys, r0.keys) < len(st.keys):
            return None
        if any(s < n < e for s, e, _ in r0.image_runs):
            return None
        return _Rendered(r0.ids[:n], r0.keys[:n], [run for run in r0.image_runs if run[1] <= n])

    async def mark(self, conv: ConvHandle, keep: bool = False) -> MarkId:
        """Pin a checkpoint at the current end. keep=True leaves earlier marks pinned
        (used for the per-turn screenshot mark that grounding forks from).

        Calls: _add_checkpoint on the MLX worker. Needs: nothing else.
        """
        st: _ConvState = conv.private
        async with st.lock:
            def _do():
                """Unpin older marks (unless keep) and pin a checkpoint at the end. Calls: _add_checkpoint."""
                if not keep:
                    # Keep the first pinned checkpoint after position 0 (end of L1, used to
                    # rebuild L2 when old turns are dropped); the newest mark replaces the rest.
                    pinned = [c for c in st.checkpoints[1:] if c.pinned]
                    for c in pinned[1:]:
                        c.pinned = False
                return self._add_checkpoint(st, pinned=True).n_tokens

            n = await self.worker.run(_do, PRIO_PREFILL)
        return MarkId(tuple(conv.messages), tuple(conv.open_parts), n)

    async def rollback(self, conv: ConvHandle, mark: MarkId) -> None:
        """Restore the message state to a mark; the cache follows lazily on the next prefill.

        Calls: nothing. Needs: a mark from `mark`.
        """
        # Message state is restored now; the cache is restored lazily by the next
        # prefill's token diff, which picks the newest checkpoint at or before the
        # divergence point (the mark's checkpoint is pinned).
        conv.messages = list(mark.messages)
        conv.open_parts = list(mark.open_parts)

    async def fork(self, conv: ConvHandle, mark: MarkId) -> ConvHandle | None:
        """A private copy of the conversation at a mark, usable while the original
        keeps generating (no lock needed: the cache prefix before a checkpoint is never
        rewritten). Returns None if the checkpoint was evicted.

        Calls: lm.make_cache, mlx.core (copies KV prefixes), _snapshot.
        Needs: a pinned mark (turn.py marks right after the screenshot); used by vision/ground.py.
        """
        import mlx.core as mx

        st: _ConvState = conv.private

        def _do():
            """Build the forked cache from the mark's checkpoint on the MLX worker. Calls: make_cache, mx.eval."""
            cp = next((c for c in st.checkpoints if c.n_tokens == mark.token), None)
            if cp is None:
                return None
            cache = self.lm.make_cache()
            arrays = []
            for c, saved in zip(cache, cp.layers):
                if saved[0] == "kv":
                    _, k, v, off = saved
                    if k is not None:
                        c.keys, c.values = mx.array(k[..., :off, :]), mx.array(v[..., :off, :])
                        arrays += [c.keys, c.values]
                    c.offset = off
                else:
                    c.cache = list(saved[1])
            mx.eval(arrays)
            new = _ConvState(cache=cache, keys=list(st.keys[: cp.n_tokens]), next_pos=cp.next_pos)
            new.checkpoints = [self._snapshot(new, pinned=True)]
            return new

        st2 = await self.worker.run(_do, PRIO_TALK)
        if st2 is None:
            return None
        return ConvHandle(id=conv.id + "-fork", messages=list(mark.messages), open_parts=list(mark.open_parts), private=st2)

    async def cancel(self, conv: ConvHandle) -> None:
        """Set the cancel flag; generation stops at the next token or prefill chunk. Calls: nothing. Needs: nothing."""
        st: _ConvState = conv.private
        st.cancel.set()

    def generate(self, conv: ConvHandle, final: Fragment, params: GenParams) -> AsyncIterator[str]:
        """Add the final fragment (the transcript), close the user message and stream the reply.

        Calls: apply_fragment, full_messages, _generate. Needs: an open conversation.
        """
        apply_fragment(conv, final)
        st: _ConvState = conv.private
        msgs = full_messages(conv)
        conv.messages = msgs
        conv.open_parts = []
        return self._generate(st, msgs, params, conv, PRIO_TALK)

    async def _generate(self, st: _ConvState, msgs: list[ChatMessage], params: GenParams, conv: ConvHandle | None, prio: int,
                        tools: list[dict] | None = None) -> AsyncIterator[str]:
        """Prefill what is new, checkpoint the prompt end, then sample token by token and yield text.

        Calls: _render_full, _prefill, _add_checkpoint, _make_sampler, _step_ahead, tokenizer.decode.
        Needs: nothing else; stops on end-of-turn tokens, stop strings, max_tokens or cancel.
        """
        stats = GenStats()
        if conv is not None:
            conv.last_stats = stats
        t0 = time.monotonic()
        async with st.lock:
            st.cancel.clear()
            r = await self.worker.run(lambda: self._render_full(msgs, params.enable_thinking, tools), prio)
            logits = await self._prefill(st, r, stats, min(prio + 1, PRIO_BACKGROUND), need_logits=True)
            if logits is None:
                raise RuntimeError("no logits after prefill")
            # Checkpoint the end of the prompt: the next call in a multi-step exchange
            # (agent tool loop, 3D repair round) starts with this exact prefix.
            await self.worker.run(lambda: self._add_checkpoint(st), prio)
            sampler = self._make_sampler(params)
            generated: list[int] = []
            emitted = ""
            t_first = None
            stop_strs = list(params.stop)
            ahead = None  # the next token, sampled on the GPU while this one is handed out (_step_ahead)
            for _ in range(params.max_tokens):
                if st.cancel.is_set():
                    break
                tok, ahead = await self.worker.run(
                    lambda ahead=ahead: self._step_ahead(st, logits, ahead, sampler, params), prio
                )
                if t_first is None:
                    t_first = time.monotonic()
                    stats.t_first_token_ms = (t_first - t0) * 1000
                if tok in self.eos_ids:
                    break
                generated.append(tok)
                text = self.tokenizer.decode(generated)
                if text.endswith("�"):
                    continue
                new = text[len(emitted) :]
                if not new:
                    continue
                stop_hit = next((s for s in stop_strs if s in text), None)
                if stop_hit:
                    cut = text.index(stop_hit)
                    if cut > len(emitted):
                        yield text[len(emitted) : cut]
                    break
                emitted = text
                yield new
            stats.gen_tokens = len(generated)
            if t_first and len(generated) > 1:
                stats.decode_tps = (len(generated) - 1) / max(1e-6, time.monotonic() - t_first)

    def _make_sampler(self, params: GenParams):
        """Sampler for temperature / top_p / min_p / top_k. Calls: mlx_lm.sample_utils.make_sampler. Needs: nothing."""
        from mlx_lm.sample_utils import make_sampler

        return make_sampler(
            temp=params.temperature, top_p=params.top_p if params.top_p < 1.0 else 0.0,
            min_p=params.min_p, top_k=params.top_k,
        )

    @staticmethod
    def _sample_lazy(logits, seen, sampler, params):
        """The sampled token as a lazy array: presence penalty on the tokens marked in `seen`, then
        the sampler. Same arithmetic as the earlier per-token .at[].add penalty (x - pp where seen, x - 0 elsewhere, in the
        logits' dtype), so greedy output is the same as the unpipelined loop it replaced. Calls: sampler, mlx.core."""
        import mlx.core as mx

        lg = logits if seen is None else logits - params.presence_penalty * seen
        return sampler(lg - mx.logsumexp(lg, axis=-1, keepdims=True))

    def _step_ahead(self, st: _ConvState, logits, ahead, sampler, params: GenParams):
        """One pipelined decode step (the mlx_lm pattern): feed the token sampled by the previous step,
        queue the forward pass and the next token's sampling on the GPU with async_eval, and only then
        wait for this token's value. The GPU computes the next token while Python hands this one out,
        decodes it and builds the next graph, instead of idling between steps.

        The cache ends up exactly as with the unpipelined loop: every returned token has been fed (an end-of-turn
        token too), nothing past it. `ahead` is (lazy token, presence mask) from the previous call,
        or None on the first step, which samples from the prompt's `logits`.

        Calls: _sample_lazy, the language model, mlx.core.async_eval. Needs: runs on the MLX worker.
        """
        import mlx.core as mx

        tok_i = None
        if ahead is None:
            seen = mx.zeros(logits.shape, dtype=logits.dtype) if params.presence_penalty else None
            y = self._sample_lazy(logits, seen, sampler, params)
            tok_i = int(y.item())  # the prompt's logits are ready: the first token costs only the sampling
        else:
            y, seen = ahead
        out = self.lm(
            y.reshape(1, 1),
            cache=st.cache,
            position_ids=mx.full((3, 1, 1), st.next_pos, dtype=mx.int32),
        )
        new_logits = out.logits[:, -1, :]
        if seen is not None:  # the token just fed now counts as generated for the next one's penalty
            seen = mx.where(mx.arange(seen.shape[-1]) == y, 1, seen)
        nxt = self._sample_lazy(new_logits, seen, sampler, params)
        mx.async_eval(nxt)
        if tok_i is None:
            tok_i = int(y.item())
        st.keys.append(tok_i)
        st.next_pos += 1
        st.last_logits = new_logits
        return tok_i, (nxt, seen)

    async def complete(self, messages: list[ChatMessage], params: GenParams, json_schema: dict | None = None) -> str:
        """One-shot completion on a shared side cache; the system prompt is warmed and pinned.

        json_schema is ignored on MLX (supports_json_schema = False); callers validate
        the JSON themselves. Short timeouts (< 5 s, e.g. dictation cleanup) and urgent calls
        (pointing zoom, which must keep up with the reply it points for) run at talk priority.

        Calls: _new_state, _render_warm, _prefill, _add_checkpoint, _unpin_all, _generate.
        Needs: a loaded model.
        """
        async with self._complete_lock:
            if self._complete_state is None:
                self._complete_state = await self.worker.run(self._new_state, PRIO_BACKGROUND)
            st = self._complete_state
            st.cancel.clear()
            prio = PRIO_TALK if params.urgent or (params.timeout_s and params.timeout_s < 5) else PRIO_BACKGROUND
            # Warm and pin the system prompt so repeated calls reuse it.
            if messages and messages[0].role == "system":
                await self._warm_system(st, messages[0], prio)

            async def _run() -> str:
                """Collect the generated text. Calls: _generate."""
                out = []
                async for piece in self._generate(st, list(messages), params, None, prio):
                    out.append(piece)
                return "".join(out)

            if params.timeout_s:
                try:
                    return await asyncio.wait_for(_run(), params.timeout_s)
                except asyncio.TimeoutError:
                    st.cancel.set()
                    raise
            return await _run()

    async def _warm_system(self, st: _ConvState, system: ChatMessage, prio: int) -> None:
        """Prefill a system prompt on the side cache and pin its end (complete() starts from there).
        Only what differs from the cached prompt is fed. Calls: _render_warm, _prefill, _unpin_all,
        _add_checkpoint. Needs: the caller to hold _complete_lock."""
        async with st.lock:
            conv = ConvHandle("complete", [system], private=st)
            r = await self.worker.run(lambda: self._render_warm(conv), prio)
            await self._prefill(st, r, GenStats(), prio)
            await self.worker.run(lambda: (self._unpin_all(st), self._add_checkpoint(st, pinned=True)), prio)

    async def prewarm(self, system: ChatMessage) -> None:
        """Get a complete() call's system prompt ready before the call. Dictation warms the cleanup
        prompt for the focused app as recording starts, so on release only the transcript is new
        (the prompt names the app, so it changed whenever you dictated into a different one).
        A failure is ignored: complete() warms the prompt itself.

        Calls: _new_state, _warm_system. Needs: a loaded model.
        """
        try:
            async with self._complete_lock:
                if self._complete_state is None:
                    self._complete_state = await self.worker.run(self._new_state, PRIO_BACKGROUND)
                st = self._complete_state
                st.cancel.clear()
                await self._warm_system(st, system, PRIO_PREFILL)
        except Exception:  # noqa: BLE001
            log.debug("prewarm failed", exc_info=True)

    async def chat_tools(self, messages: list[ChatMessage], tools: list[dict], params: GenParams):
        """One model step with tools. Returns (text, tool_calls). Stateless like complete().

        The chat template renders the tools; <tool_call> XML is parsed from the output.

        Calls: _new_state, _generate (with tools), llm.engine.parse_xml_tool_calls.
        Needs: tool schemas from agents/tools; used by agents/loop.py.
        """
        from .engine import parse_xml_tool_calls

        async with self._complete_lock:
            if self._complete_state is None:
                self._complete_state = await self.worker.run(self._new_state, PRIO_BACKGROUND)
            st = self._complete_state
            st.cancel.clear()
            out = []
            async for piece in self._generate(st, list(messages), params, None, PRIO_BACKGROUND, tools=tools):
                out.append(piece)
            text = "".join(out)
        if "</think>" in text:
            text = text.split("</think>", 1)[1]
        return parse_xml_tool_calls(text)

    # ------------------------------------------------------------- utilities
    def count_tokens(self, text: str) -> int:
        """Token count of plain text. Calls: tokenizer.encode. Needs: a loaded tokenizer."""
        return len(self.tokenizer.encode(text, add_special_tokens=False))
