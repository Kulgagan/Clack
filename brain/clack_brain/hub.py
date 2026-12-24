"""Make sure a Hugging Face model is on this Mac before its loader asks for it, with download progress.

The speech loaders (parakeet_mlx.from_pretrained, mlx_audio's load_model) download from the
Hugging Face Hub on first use, silently. Fetching the same files first, while watching the bytes
land in the cache, lets the first window and Home show "Downloading speech recognition · 42%".
Afterwards the loaders find everything cached.

Progress is read from the repo's cache folder, not from huggingface_hub internals: both its plain
and its Xet downloads write `blobs/<etag>…incomplete` files there until each file is complete.

The LLMs come through here too when their folder from models.toml is missing (the downloadable
app): they land in the Hugging Face cache and load from the snapshot folder (local_folder).

Calls: huggingface_hub (snapshot_download, HfApi.model_info, constants.HF_HUB_CACHE).
Needs: network only when a model is missing.
Used by: runtime.ModelManager.load_all (speech recognition, voice and the MLX LLMs; missing_bytes
    for the disk space check), server.Brain (retries a DownloadFailed).
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import fnmatch
import json
import logging
import os
from pathlib import Path
from typing import Awaitable, Callable

log = logging.getLogger(__name__)

Progress = Callable[[int, "int | None"], Awaitable[None]]

_sizes: dict[tuple[str, tuple[str, ...]], int] = {}  # total_bytes answers, so a size is asked for once


class DownloadFailed(Exception):
    """A model could not be downloaded: no network, the Hub unreachable, or not enough disk space.

    The message is the whole sentence the first window shows. server.Brain tries again after a
    while instead of giving up. Calls: nothing. Needs: nothing.
    """


def no_space(exc: BaseException) -> bool:
    """True when the disk filling up caused this error (ENOSPC anywhere in its chain).

    Calls: nothing. Needs: nothing.
    """
    seen: set[int] = set()
    e: BaseException | None = exc
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if getattr(e, "errno", None) == errno.ENOSPC or "No space left on device" in str(e):
            return True
        e = e.__cause__ or e.__context__
    return False


def _is_local(repo_id: str) -> bool:
    """True when the model id is a folder on disk (nothing to download). Calls: nothing. Needs: nothing."""
    return Path(os.path.expanduser(repo_id)).is_dir()


def is_cached(repo_id: str, patterns: list[str] | None = None) -> bool:
    """True when the repo's snapshot is in the cache with a config.json and some *.safetensors.

    Every model needs those two; a snapshot without them was cut short. A model split into shards
    also needs every shard its model.safetensors.index.json lists (a download stopped part-way leaves
    the first shards without the rest). `patterns` are the files that were downloaded: huggingface_hub
    2.x calls a snapshot without the repo's other files (README.md, ...) incomplete unless told.
    Calls: huggingface_hub.snapshot_download(local_files_only=True), json. Needs: nothing.
    """
    from huggingface_hub import snapshot_download

    try:
        folder = Path(snapshot_download(repo_id, local_files_only=True, allow_patterns=patterns))
    except Exception:  # noqa: BLE001  (LocalEntryNotFoundError and friends: not cached)
        return False
    if not (folder / "config.json").exists() or not any(folder.rglob("*.safetensors")):
        return False
    index = folder / "model.safetensors.index.json"
    if index.exists():
        try:
            shards = set(json.loads(index.read_text()).get("weight_map", {}).values())
        except (OSError, ValueError):
            return False
        return all((folder / shard).exists() for shard in shards)
    return True


def local_folder(repo_id: str, patterns: list[str] | None = None) -> str:
    """The cached snapshot folder of a repo (what an MLX loader is given as its path), judged complete
    against the `patterns` it was downloaded with.

    Calls: huggingface_hub.snapshot_download(local_files_only=True). Needs: the repo cached (ensure);
        raises if it is not.
    """
    from huggingface_hub import snapshot_download

    return snapshot_download(repo_id, local_files_only=True, allow_patterns=patterns)


def total_bytes(repo_id: str, patterns: list[str]) -> int | None:
    """Size of the files the loader will fetch, from the Hub's file list (None if it can't say).

    Calls: huggingface_hub.HfApi.model_info(files_metadata=True), fnmatch. Needs: network the first
        time for each repo (answers are kept for the rest of the run).
    """
    from huggingface_hub import HfApi

    key = (repo_id, tuple(patterns))
    if key in _sizes:
        return _sizes[key]
    try:
        info = HfApi().model_info(repo_id, files_metadata=True)
    except Exception:  # noqa: BLE001  (offline or rate-limited: show bytes without a percentage)
        log.info("no file sizes for %s", repo_id)
        return None
    sizes = [s.size or 0 for s in info.siblings or [] if any(fnmatch.fnmatch(s.rfilename, p) for p in patterns)]
    if sum(sizes):
        _sizes[key] = sum(sizes)
    return sum(sizes) or None


def missing_bytes(repo_id: str, patterns: list[str]) -> int | None:
    """How much of a repo is still to download: 0 when it is a local folder or fully cached, else its
    size minus what an earlier, interrupted download left in the cache (None if the size is unknown).

    Calls: _is_local, is_cached, total_bytes, cache_folder, bytes_on_disk. Needs: network when missing.
    """
    if _is_local(repo_id) or is_cached(repo_id, patterns):
        return 0
    total = total_bytes(repo_id, patterns)
    if total is None:
        return None
    return max(0, total - bytes_on_disk(cache_folder(repo_id)))


@contextlib.contextmanager
def offline():
    """No Hub requests inside: for loaders whose files are already cached (ensure just checked).
    parakeet_mlx and mlx_audio otherwise ask the Hub whether each cached file is current on every
    start, about 1.5 s of network on each launch (and a wait when the network is slow).
    Calls: huggingface_hub.constants. Needs: nothing; the previous setting is restored.
    """
    from huggingface_hub import constants

    before = constants.HF_HUB_OFFLINE
    constants.HF_HUB_OFFLINE = True
    try:
        yield
    finally:
        constants.HF_HUB_OFFLINE = before


def cache_root() -> Path:
    """The Hugging Face cache folder (where downloads land). Calls: huggingface_hub.constants. Needs: nothing."""
    from huggingface_hub import constants

    return Path(constants.HF_HUB_CACHE)


def cache_folder(repo_id: str) -> Path:
    """The repo's folder in the Hugging Face cache. Calls: huggingface_hub.constants. Needs: nothing."""
    from huggingface_hub import constants

    return Path(constants.HF_HUB_CACHE) / ("models--" + repo_id.replace("/", "--"))


def bytes_on_disk(folder: Path) -> int:
    """Bytes downloaded so far: every blob, finished or `.incomplete`.

    Counts allocated blocks as well as sizes, so a file created at full size before its data
    arrives does not read as done. Calls: os.stat. Needs: nothing; a missing folder is 0.
    """
    total = 0
    blobs = folder / "blobs"
    if not blobs.is_dir():
        return 0
    for f in blobs.iterdir():
        try:
            st = f.stat()
        except OSError:  # renamed from .incomplete while we looked
            continue
        total += min(st.st_size, st.st_blocks * 512)
    return total


async def ensure(repo_id: str, patterns: list[str], on_progress: Progress, poll: float = 0.5) -> bool:
    """Download the repo's matching files unless they are cached, reporting (done, total) bytes.

    Returns True if it downloaded, False if there was nothing to do. Raises the download's error.
    Calls: is_cached, total_bytes, huggingface_hub.snapshot_download (in a thread), bytes_on_disk,
        on_progress about every `poll` seconds. Needs: network when the model is missing.
    """
    if _is_local(repo_id) or await asyncio.to_thread(is_cached, repo_id, patterns):
        return False
    from huggingface_hub import snapshot_download

    folder = cache_folder(repo_id)
    done = bytes_on_disk(folder)
    await on_progress(done, None)  # show "downloading" before the size lookup
    total = await asyncio.to_thread(total_bytes, repo_id, patterns)
    log.info("downloading %s (%s bytes)", repo_id, total)
    task = asyncio.ensure_future(asyncio.to_thread(snapshot_download, repo_id, allow_patterns=patterns))
    while not task.done():
        done = max(done, bytes_on_disk(folder))  # a file that is being renamed is in neither name for a moment: 4.5 GB, then 0, then 4.5 GB
        await on_progress(done, total)
        await asyncio.wait({task}, timeout=poll)
    task.result()  # re-raise a failed download
    await on_progress(total or bytes_on_disk(folder), total)
    return True
