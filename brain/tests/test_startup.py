"""Startup progress: the steps, the summary line, download progress from the cache, and the load order."""

import time

import huggingface_hub
import pytest
from huggingface_hub import constants as hf_constants

from clack_brain import hub, runtime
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


async def test_ensure_reports_bytes_as_they_land(hf_cache, monkeypatch):
    blobs = hub.cache_folder("org/model") / "blobs"

    def fake_snapshot(repo, local_files_only=False, allow_patterns=None):
        if local_files_only:
            raise FileNotFoundError("not cached")
        blobs.mkdir(parents=True, exist_ok=True)
        part = blobs / "abc.incomplete"
        for _ in range(4):  # 4 x 250 bytes, like a download in chunks
            with part.open("ab") as f:
                f.write(b"x" * 250)
            time.sleep(0.03)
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

