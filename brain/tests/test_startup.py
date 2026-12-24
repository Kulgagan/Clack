"""Startup progress: the steps, the summary line, download progress from the cache, and the load order."""

import asyncio
import errno
import json
import time

import huggingface_hub
import pytest
from huggingface_hub import constants as hf_constants

from clack_brain import hub, runtime, sysinfo
from clack_brain.llm.profiles import ModelsConfig, ModelSpec
from clack_brain.protocol import ModelsProgress
from clack_brain.settings import Settings
from clack_brain.startup import StartupProgress, Step


def _steps():
    return [Step("stt", "Speech recognition"), Step("tts", "Voice"), Step("talk", "Main model"), Step("warmup", "Warm-up")]


async def test_summary_follows_the_active_step():
    p = StartupProgress()
    assert p.summary() == "Starting"
    p.plan(_steps())
    await p.set("stt", "downloading", 0, None)
    assert p.summary() == "Downloading speech recognition"
    await p.set("stt", "downloading", 420, 1000)
    assert p.summary() == "Downloading speech recognition · 42%"
    await p.set("stt", "downloading", 1000, 1000)
    assert p.summary().endswith("· 99%")  # 100% only once it is loaded
    await p.set("stt", "ready")
    await p.set("talk", "loading")
    assert p.summary() == "Loading main model"
    await p.set("talk", "ready")
    await p.set("warmup", "loading")
    assert p.summary() == "Warming up"
    await p.finish()
    assert p.ready and p.summary() == "Ready"
    assert all(s["state"] == "ready" for s in p.to_dict()["steps"])


async def test_fail_marks_the_step_in_progress_and_notifies():
    calls = []

    async def changed():
        calls.append(1)

    p = StartupProgress(changed)
    p.plan(_steps())
    await p.set("stt", "ready")
    await p.set("tts", "downloading", 5, 10)
    await p.fail("no network")
    d = p.to_dict()
    assert [s["state"] for s in d["steps"]] == ["ready", "failed", "waiting", "waiting"]
    assert d["error"] == "no network" and d["summary"] == "Could not load models" and not d["ready"]
    assert len(calls) == 3
    ModelsProgress(**d)  # the dict is a valid models.progress message


# ------------------------------------------------------------------ hub.ensure
@pytest.fixture
def hf_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(hf_constants, "HF_HUB_CACHE", str(tmp_path))
    return tmp_path


async def test_ensure_skips_local_folders_and_cached_repos(tmp_path, hf_cache, monkeypatch):
    seen = []

    async def progress(done, total):
        seen.append((done, total))

    assert await hub.ensure(str(tmp_path), ["*.json"], progress) is False  # a folder on disk
    snap = hf_cache / "snap"
    snap.mkdir()
    (snap / "config.json").write_text("{}")
    (snap / "model.safetensors").write_bytes(b"x")
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda repo, **kw: str(snap))
    assert await hub.ensure("org/cached", ["*.json"], progress) is False
    assert seen == []


async def test_a_download_never_goes_backwards(hf_cache, monkeypatch):
    """A file on the way from "abc.incomplete" to "abc" was in neither name for a moment, and 4.5 GB became 0."""
    sizes, seen = iter([0, 500, 0, 700, 700, 700]), []
    monkeypatch.setattr(hub, "bytes_on_disk", lambda folder: next(sizes, 1000))
    monkeypatch.setattr(hub, "is_cached", lambda *a: False)
    monkeypatch.setattr(hub, "total_bytes", lambda *a: 1000)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda *a, **k: [time.sleep(0.002) for _ in range(2000) if len(seen) < 5])

    async def progress(done, total):
        seen.append(done)

    await hub.ensure("org/model", ["*.safetensors"], progress, poll=0.005)
    assert seen[:4] == [0, 500, 500, 700] and seen == sorted(seen), seen


async def test_ensure_reports_bytes_as_they_land(hf_cache, monkeypatch):
    blobs = hub.cache_folder("org/model") / "blobs"

    def fake_snapshot(repo, local_files_only=False, allow_patterns=None):
        if local_files_only:
            raise FileNotFoundError("not cached")
        blobs.mkdir(parents=True, exist_ok=True)
        part = blobs / "abc.incomplete"
        for k in range(1, 5):  # 4 x 250 bytes, like a download in chunks; the next one when this one was reported, however busy the Mac is
            with part.open("ab") as f:
                f.write(b"x" * 250)
            end = time.monotonic() + 5
            while not any(d >= 250 * k for d, _ in seen) and time.monotonic() < end:
                time.sleep(0.002)
        part.rename(blobs / "abc")
        return str(blobs.parent)

    class FakeApi:
        def model_info(self, repo, files_metadata=False):
            file = lambda name, size: type("S", (), {"rfilename": name, "size": size})()  # noqa: E731
            return type("I", (), {"siblings": [file("model.safetensors", 1000), file("README.md", 99)]})()

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot)
    monkeypatch.setattr(huggingface_hub, "HfApi", FakeApi)
    seen = []

    async def progress(done, total):
        seen.append((done, total))

    assert await hub.ensure("org/model", ["*.safetensors"], progress, poll=0.01) is True
    assert seen[0] == (0, None)                     # "downloading" shows before the size is known
    assert all(t == 1000 for _, t in seen[1:])      # README.md is not one of the patterns
    dones = [d for d, _ in seen]
    assert dones == sorted(dones) and seen[-1] == (1000, 1000)
    assert any(0 < d < 1000 for d in dones)         # saw it part-way


async def test_ensure_raises_a_failed_download(hf_cache, monkeypatch):
    def fail(repo, local_files_only=False, allow_patterns=None):
        raise OSError("offline")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fail)
    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: (_ for _ in ()).throw(OSError("offline")))

    async def progress(done, total):
        pass

    with pytest.raises(OSError):
        await hub.ensure("org/model", ["*"], progress, poll=0.01)


# ------------------------------------------------------------ ModelManager.load_all
async def test_load_all_walks_the_steps_in_order(tmp_path, monkeypatch):
    class FakeEngine:
        async def load(self):
            pass

    async def stt_load(self):
        self.model = object()

    async def tts_load(self):
        self.model = object()

    async def fake_ensure(repo_id, files, on_progress, poll=0.5):
        if "parakeet" in repo_id:  # pretend only speech recognition is missing
            await on_progress(0, None)
            await on_progress(500, 1000)
            return True
        return False

    monkeypatch.setattr(runtime, "make_engine", lambda spec, worker: FakeEngine())
    monkeypatch.setattr(runtime.ParakeetSTT, "load", stt_load)
    monkeypatch.setattr(runtime.KokoroTTS, "load", tts_load)
    monkeypatch.setattr(runtime.hub, "ensure", fake_ensure)
    _offline_hub(monkeypatch)
    opened = []  # the speakers open once the voice is loaded (no real audio device in tests)
    monkeypatch.setattr(runtime.AudioPlayer, "open", lambda self: opened.append(mm.tts is not None and mm.tts.model is not None))

    statuses, snapshots = [], []

    async def status(state, detail=None):
        statuses.append((state, detail))

    mm = None

    async def on_progress():
        snapshots.append(mm.progress.to_dict())

    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=status, on_progress=on_progress)
    await mm.load_all()

    ids = [s["id"] for s in snapshots[0]["steps"]]
    assert ids[:2] == ["stt", "tts"] and ids[-1] == "warmup"
    assert ids[2] == mm.spec("cleanup").key  # small model before the main one
    labels = {s["id"]: s["label"] for s in snapshots[0]["steps"]}
    assert labels[mm.spec("cleanup").key] == "Small model" and labels[mm.spec("talk").key] == "Main model"
    details = [d for st, d in statuses if st == "loading"]
    assert details[:3] == ["Downloading speech recognition", "Downloading speech recognition · 50%", "Loading speech recognition"]
    assert "Loading voice" in details and "Loading main model" in details and details[-1] == "Warming up"
    last = snapshots[-1]
    assert not last["ready"] and [s["state"] for s in last["steps"]][-1] == "loading"  # the caller finishes
    assert all(s["state"] == "ready" for s in last["steps"][:-1])
    assert opened == [True]

    # a second load (Reload models) starts with everything loaded already marked ready
    snapshots.clear()
    await mm.load_all()
    assert all(s["state"] == "ready" for s in snapshots[0]["steps"][:-1])


async def _no_space_check(self):
    pass


def _offline_hub(monkeypatch):
    """No disk-space lookups on the Hub, and fake snapshot folders for LLMs whose ~/models folder is
    missing (CI). Calls: monkeypatch. Needs: nothing."""
    monkeypatch.setattr(runtime.ModelManager, "_check_space", _no_space_check)
    monkeypatch.setattr(runtime.hub, "local_folder", lambda repo, patterns=None: "/hub/" + repo)


def _fake_models(monkeypatch):
    """Models that load instantly, for ModelManager tests. Calls: monkeypatch. Needs: nothing."""
    class FakeEngine:
        async def load(self):
            pass

    async def model_load(self):
        self.model = object()

    async def no_download(repo_id, files, on_progress, poll=0.5):
        return False

    monkeypatch.setattr(runtime, "make_engine", lambda spec, worker: FakeEngine())
    monkeypatch.setattr(runtime.ParakeetSTT, "load", model_load)
    monkeypatch.setattr(runtime.KokoroTTS, "load", model_load)
    monkeypatch.setattr(runtime.hub, "ensure", no_download)
    _offline_hub(monkeypatch)


async def _quiet(state, detail=None):
    pass


async def test_speakers_that_fail_to_open_do_not_stop_loading(tmp_path, monkeypatch):
    _fake_models(monkeypatch)

    def broken(self):
        raise RuntimeError("no output device")

    monkeypatch.setattr(runtime.AudioPlayer, "open", broken)
    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet)
    await mm.load_all()  # the first reply opens them instead
    assert mm.ready.is_set()


async def test_speakers_stay_closed_with_the_voice_turned_off(tmp_path, monkeypatch):
    _fake_models(monkeypatch)
    opened = []
    monkeypatch.setattr(runtime.AudioPlayer, "open", lambda self: opened.append(1))
    settings = Settings(tmp_path / "settings.toml")
    settings.set("voice.tts_enabled", False)
    mm = runtime.ModelManager(settings, worker=None, status=_quiet)
    await mm.load_all()
    assert opened == []



# ------------------------------------------------------------ the downloadable app: LLMs from the Hub
async def test_is_cached_needs_every_shard(hf_cache, monkeypatch):
    snap = hf_cache / "snap"
    snap.mkdir()
    (snap / "config.json").write_text("{}")
    (snap / "model-00001-of-00002.safetensors").write_bytes(b"x")
    index = {"weight_map": {"a": "model-00001-of-00002.safetensors", "b": "model-00002-of-00002.safetensors"}}
    (snap / "model.safetensors.index.json").write_text(json.dumps(index))
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda repo, **kw: str(snap))
    assert hub.is_cached("org/big") is False  # stopped after the first shard
    (snap / "model-00002-of-00002.safetensors").write_bytes(b"x")
    assert hub.is_cached("org/big") is True


def test_is_cached_judges_a_snapshot_by_the_files_it_downloaded(hf_cache, monkeypatch):
    snap = hf_cache / "snap"
    snap.mkdir()
    (snap / "config.json").write_text("{}")
    (snap / "model.safetensors").write_bytes(b"x")

    def snapshot(repo, local_files_only=False, allow_patterns=None):
        if allow_patterns is None:  # huggingface_hub 2.x: README.md and friends were never fetched
            raise FileNotFoundError("incomplete snapshot")
        return str(snap)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot)
    assert hub.is_cached("org/speech", ["config.json", "model.safetensors"]) is True
    assert hub.local_folder("org/speech", ["*.json"]) == str(snap)


def _two_llms(tmp_path):
    """A profile with a main model whose folder is missing (it has a repo) and a small one on disk.
    Calls: nothing. Needs: a temp folder."""
    local = tmp_path / "Small-local"
    local.mkdir()
    roles = {"talk": "big", "scene3d": "big", "cleanup": "small", "summary": "big"}
    models = {"big": ModelSpec(key="big", engine="mlx", path=str(tmp_path / "missing"), repo="org/Big-4bit"),
              "small": ModelSpec(key="small", engine="mlx", path=str(local), repo="org/Small-4bit")}
    return ModelsConfig(profiles={"balanced": roles}, models=models), local


async def test_a_missing_llm_folder_downloads_from_its_repo(tmp_path, monkeypatch):
    _fake_models(monkeypatch)
    cfg, local = _two_llms(tmp_path)
    fetched, made = [], {}

    async def fake_ensure(repo_id, files, on_progress, poll=0.5):
        if repo_id.startswith("org/"):
            fetched.append((repo_id, files))
            await on_progress(500, 1000)
            return True
        return False

    def make(spec, worker):
        made[spec.key] = spec.path
        return type("E", (), {"load": lambda self: _no_space_check(self)})()

    monkeypatch.setattr(runtime.hub, "ensure", fake_ensure)
    monkeypatch.setattr(runtime, "make_engine", make)
    monkeypatch.setattr(runtime.hub, "local_folder", lambda repo, patterns=None: str(tmp_path / "snapshots" / repo))
    snapshots = []
    mm = None

    async def on_progress():
        snapshots.append(mm.progress.to_dict())

    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet, models=cfg,
                              on_progress=on_progress)
    await mm.load_all()

    assert fetched == [("org/Big-4bit", runtime.LLM_FILES)]  # the small one is on disk: no download
    assert made == {"big": str(tmp_path / "snapshots" / "org/Big-4bit")}
    assert cfg.models["big"].path == str(tmp_path / "missing")  # the shared spec is left alone
    details = {s["id"]: s["detail"] for s in snapshots[0]["steps"]}
    assert details["big"] == "Big-4bit" and details["small"] == "Small-local"
    big = [next(st for st in snap["steps"] if st["id"] == "big") for snap in snapshots]
    assert any(b["state"] == "downloading" and (b["done_bytes"], b["total_bytes"]) == (500, 1000) for b in big)
    states = [b["state"] for b in big]
    assert states.index("downloading") < states.index("loading") < states.index("ready")


@pytest.mark.parametrize("error, words", [
    (OSError("Connection refused"), "Could not download Clack's speech recognition. Check your internet connection"),
    (OSError(errno.ENOSPC, "No space left on device"), "Not enough disk space to download Clack's speech recognition."),
])
async def test_a_failed_download_is_one_sentence_and_retryable(tmp_path, monkeypatch, error, words):
    _fake_models(monkeypatch)

    async def broken(repo_id, files, on_progress, poll=0.5):
        raise error

    monkeypatch.setattr(runtime.hub, "ensure", broken)
    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet)
    with pytest.raises(hub.DownloadFailed) as caught:
        await mm.load_all()
    assert str(caught.value).startswith(words) and "try again" in str(caught.value)
    assert runtime.load_error_text(caught.value) == str(caught.value)  # already says what to do


def test_other_load_errors_say_how_to_try_again():
    text = runtime.load_error_text(RuntimeError("bad weights"))
    assert "bad weights" not in text and text.endswith("Choose Reload models in Home > Settings to try again.")  # the reason is for the log


async def test_space_check_refuses_downloads_that_will_not_fit(tmp_path, monkeypatch):
    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet)
    monkeypatch.setattr(mm, "_missing", lambda: [("org/a", ["*"]), ("org/b", ["*"])])
    sizes = {"org/a": 6_000_000_000, "org/b": 2_000_000_000}
    monkeypatch.setattr(runtime.hub, "missing_bytes", lambda repo, files: sizes[repo])
    monkeypatch.setattr(sysinfo, "free_disk_bytes", lambda path: 5_000_000_000)
    with pytest.raises(hub.DownloadFailed, match=r"need 9\.1 GB and 5\.0 GB is free"):
        await mm._check_space()
    monkeypatch.setattr(sysinfo, "free_disk_bytes", lambda path: 20_000_000_000)
    await mm._check_space()  # fits
    monkeypatch.setattr(runtime.hub, "missing_bytes", lambda repo, files: None)
    monkeypatch.setattr(sysinfo, "free_disk_bytes", lambda path: 1)
    await mm._check_space()  # sizes unknown (offline): the download itself will say what is wrong


async def test_the_dictation_model_is_only_in_memory_while_used(tmp_path, monkeypatch):
    made, dropped = [], []

    class FakeEngine:
        def __init__(self, key):
            self.key = key

        async def load(self):
            made.append(self.key)

        async def unload(self):
            dropped.append(self.key)

    monkeypatch.setattr(runtime, "make_engine", lambda spec, worker: FakeEngine(spec.key))
    monkeypatch.setattr(runtime, "SMALL_IDLE_S", 0.05)
    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet)
    mm._weights = lambda key, spec: asyncio.sleep(0, "somewhere")
    small, big = mm.spec("cleanup").key, mm.spec("talk").key
    await mm._load_model(small)
    await mm._load_model(big)
    assert made == [big] and mm.engine("cleanup") is None  # fetched, not loaded
    a, b = await asyncio.gather(mm.cleanup_engine(), mm.cleanup_engine())
    assert a is b and made == [big, small]  # two at once load it once
    await asyncio.sleep(0.15)
    assert dropped == [small] and mm.engine("cleanup") is None and mm.engine("talk") is not None
    assert (await mm.cleanup_engine()).key == small and made == [big, small, small]


async def test_the_dictation_model_leaves_when_a_question_begins_but_never_while_it_works(tmp_path, monkeypatch):
    """The eight-hour soak: it stayed two minutes after every dictation, next to the answers of the big one: 9.2 instead of 8.1 GB."""
    dropped = []

    class FakeEngine:
        def __init__(self, key):
            self.key = key

        async def load(self):
            await asyncio.sleep(0.05)

        async def unload(self):
            dropped.append(self.key)

    monkeypatch.setattr(runtime, "make_engine", lambda spec, worker: FakeEngine(spec.key))
    monkeypatch.setattr(runtime, "SMALL_BUSY_S", 0.1)
    mm = runtime.ModelManager(Settings(tmp_path / "settings.toml"), worker=None, status=_quiet)
    mm._weights = lambda key, spec: asyncio.sleep(0, "somewhere")
    small = mm.spec("cleanup").key
    await mm.rest_small_model()  # not there: nothing to do
    await mm.cleanup_engine()
    t0 = time.monotonic()
    await mm.rest_small_model()
    assert dropped == [small] and mm.engine("cleanup") is None and time.monotonic() - t0 >= 0.05  # what it was writing is finished first
    await mm.cleanup_engine()
    rest = asyncio.create_task(mm.rest_small_model())
    await asyncio.sleep(0.05)
    await mm.cleanup_engine()  # the next dictation began meanwhile
    await rest
    assert dropped == [small] and mm.engine("cleanup") is not None
    mm._small_timer.cancel()
