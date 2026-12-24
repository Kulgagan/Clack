import asyncio
import threading
import time

import numpy as np

from clack_brain.tts.player import SpeechPipeline


class FakeTTS:
    sample_rate = 24000

    async def synthesize(self, text, voice=None, speed=None):
        await asyncio.sleep(0.01)
        return np.zeros(2400, dtype=np.float32)  # 0.1 s


class FakePlayer:
    """Mimics AudioPlayer. If `working`, a thread 'plays' each segment for 0.1 s."""

    def __init__(self, working: bool) -> None:
        self.working = working
        self.callbacks = 0
        self.on_segment_start = None
        self.on_drained = None
        self.q = []
        self.restarted = False

    @property
    def busy(self):
        return bool(self.q)

    def enqueue(self, tag, audio):
        self.q.append(tag)
        if self.working:
            def play():
                self.callbacks += 1
                self.on_segment_start(tag)
                threading.Event().wait(0.1)
                self.callbacks += 1
                self.q.remove(tag)
                if not self.q:
                    self.on_drained()
            threading.Thread(target=play).start()

    def clear(self):
        self.q.clear()

    def restart(self):
        self.restarted = True
        self.clear()


async def run_pipeline(player):
    started, errors = [], []
    done = asyncio.Event()
    sp = SpeechPipeline(FakeTTS(), player, started.append, done.set, on_error=errors.append, ms_per_word=1)
    for i, text in enumerate(["Open the settings.", "Click Displays.", "Turn on Night Shift."]):
        sp.say(i, text)
    sp.end()
    await asyncio.wait_for(done.wait(), 5)
    return started, errors


async def test_pipeline_plays_all_sentences():
    started, errors = await run_pipeline(FakePlayer(working=True))
    assert started == [0, 1, 2] and errors == []


async def test_without_a_speaker_the_reply_is_shown_and_ends():
    """It never ended before: no captions, nothing said, "speaking" for up to five minutes."""
    class Mute(FakePlayer):
        def open(self):
            raise RuntimeError("could not open the audio output: no default output device")

    started, errors = await run_pipeline(Mute(working=False))
    assert started == [0, 1, 2] and len(errors) == 1 and "showing the words" in errors[0] and "device" not in errors[0]


async def test_a_voice_that_fails_in_the_middle_shows_the_rest():
    class Hoarse(FakeTTS):
        n = 0

        async def synthesize(self, text, voice=None, speed=None):
            self.n += 1
            if self.n == 2:
                raise ValueError("bad phonemes")
            return await super().synthesize(text)

    started, errors = [], []
    done = asyncio.Event()
    sp = SpeechPipeline(Hoarse(), FakePlayer(working=True), started.append, done.set, on_error=errors.append, ms_per_word=1)
    for i in range(3):
        sp.say(i, "Open the settings.")
    sp.end()
    await asyncio.wait_for(done.wait(), 5)
    assert sorted(started) == [0, 1, 2] and len(errors) == 1


def test_another_sound_output_is_used_from_the_next_reply_on():
    from clack_brain.tts.player import AudioPlayer

    p, closed = AudioPlayer(), []
    p.close = lambda: closed.append(1)
    p._sent_seq = 1  # something is playing
    p.device_changed()
    assert not closed and p._stale
    p._done_seq = 1
    p.device_changed()
    assert closed and not p._stale


async def test_stalled_device_falls_back_to_captions():
    p = FakePlayer(working=False)
    started, errors = await run_pipeline(p)
    assert sorted(started) == [0, 1, 2]
    assert p.restarted and errors


class ColdPlayer:
    """Mimics AudioPlayer at startup: no output stream until the first enqueue, which opens it (blocking
    the event loop like a real CoreAudio open), then the device calls back every 20 ms. With `dies_after`
    the device stops calling back that long after it started (a real stall)."""

    def __init__(self, open_s: float = 0.3, first_callback_s: float = 0.05, dies_after: float | None = None) -> None:
        self.open_s, self.first_callback_s, self.dies_after = open_s, first_callback_s, dies_after
        self.callbacks = 0
        self.on_segment_start = None
        self.on_drained = None
        self.q: list[list] = []  # [tag, seconds left, started]
        self.lock = threading.Lock()
        self.stream = False
        self.restarted = False

    @property
    def busy(self):
        with self.lock:
            return bool(self.q)

    def _device(self):
        threading.Event().wait(self.first_callback_s)
        t0 = time.monotonic()
        while self.stream and (self.dies_after is None or time.monotonic() - t0 < self.dies_after):
            started, drained = [], False
            with self.lock:
                self.callbacks += 1
                if self.q:
                    item = self.q[0]
                    if not item[2]:
                        item[2] = True
                        started.append(item[0])
                    item[1] -= 0.02
                    if item[1] <= 0:
                        self.q.pop(0)
                        drained = not self.q
            for tag in started:
                self.on_segment_start(tag)
            if drained:
                self.on_drained()
            threading.Event().wait(0.02)

    def enqueue(self, tag, audio):
        if not self.stream:
            time.sleep(self.open_s)  # opening the output blocks, as sd.OutputStream(...).start() does
            self.stream = True
            threading.Thread(target=self._device, daemon=True).start()
        with self.lock:
            self.q.append([tag, len(audio) / 24000, False])

    def clear(self):
        with self.lock:
            self.q.clear()

    def restart(self):
        self.restarted = True
        self.clear()
        self.stream = False


class SlowFirstTTS(FakeTTS):
    """The first sentence takes longer than the stall limit to arrive, like a real first reply
    (the model is still writing it when the speech pipeline starts)."""

    def __init__(self) -> None:
        self.n = 0

    async def synthesize(self, text, voice=None, speed=None):
        self.n += 1
        await asyncio.sleep(1.8 if self.n == 1 else 0.01)
        return np.zeros(2400, dtype=np.float32)


async def test_first_reply_after_start_plays_although_the_output_opens_late():
    # The output only opens when the first sentence arrives, long after the pipeline started. Opening
    # takes a moment and the device's first callback comes just after: that is not a stall.
    p = ColdPlayer()
    started, errors = [], []
    done = asyncio.Event()
    sp = SpeechPipeline(SlowFirstTTS(), p, started.append, done.set, on_error=errors.append, ms_per_word=1)
    for i, text in enumerate(["Open the settings.", "Click Displays.", "Turn on Night Shift."]):
        sp.say(i, text)
    sp.end()
    await asyncio.wait_for(done.wait(), 6)
    assert errors == [] and not p.restarted
    assert started == [0, 1, 2]


async def test_device_that_stops_calling_back_mid_reply_is_still_caught():
    p = ColdPlayer(dies_after=0.05)
    started, errors = await run_pipeline(p)
    assert sorted(started) == [0, 1, 2]
    assert p.restarted and errors


# ------------------------------------------------------------------ the speaker process (tts/audio_out.py)
import time as _time  # noqa: E402

import numpy as _np  # noqa: E402


def _speaker():
    """The real AudioPlayer and the real speaker process. Calls: AudioPlayer.open."""
    from clack_brain.tts.player import AudioPlayer

    p = AudioPlayer()
    p.open()
    return p


def _wait(cond, timeout=3.0):
    end = _time.monotonic() + timeout
    while not cond() and _time.monotonic() < end:
        _time.sleep(0.01)
    return cond()


def test_speaker_process_plays_segments_in_order_and_reports_them():
    p = _speaker()
    try:
        events = []
        p.on_segment_start = lambda tag: events.append(("start", tag))
        p.on_drained = lambda: events.append(("drained",))
        p.enqueue(0, _np.zeros(2400, _np.float32))  # 0.1 s
        p.enqueue(1, _np.zeros(4800, _np.float32))  # 0.2 s
        assert p.busy
        assert _wait(lambda: ("drained",) in events)
        assert events[:2] == [("start", 0), ("start", 1)] and not p.busy
        ticks = p.callbacks
        assert ticks > 0 and _wait(lambda: p.callbacks > ticks)  # the watchdog's count keeps moving
        p.enqueue(2, _np.zeros(0, _np.float32))  # empty audio still reports its start, at once
        assert events[-1] == ("start", 2)
    finally:
        p.close()


def test_clear_drops_queued_audio_and_its_late_events():
    p = _speaker()
    try:
        events = []
        p.on_segment_start = lambda tag: events.append(tag)
        p.enqueue("long", _np.zeros(24000 * 5, _np.float32))
        p.enqueue("next", _np.zeros(2400, _np.float32))
        assert _wait(lambda: "long" in events)
        p.clear()
        assert not p.busy
        _time.sleep(0.3)
        assert "next" not in events  # dropped, and never reported
        p.enqueue("after", _np.zeros(2400, _np.float32))
        assert _wait(lambda: "after" in events) and _wait(lambda: not p.busy)
    finally:
        p.close()


def test_a_dead_speaker_process_stops_the_tick_count_and_restart_starts_a_new_one():
    p = _speaker()
    try:
        p.enqueue("x", _np.zeros(24000 * 5, _np.float32))
        p._proc.kill()
        _time.sleep(0.5)
        frozen = p.callbacks
        _time.sleep(0.5)
        assert p.callbacks == frozen and p.busy  # what SpeechPipeline's watchdog looks for
        p.restart()
        started = []
        p.on_segment_start = started.append
        p.enqueue("y", _np.zeros(2400, _np.float32))  # starts a fresh process
        assert _wait(lambda: started == ["y"])
    finally:
        p.close()
    assert p._proc is None


async def test_a_line_spoken_after_the_reply_is_not_one_of_its_sentences():
    """The player keeps the last reply's callback; Brain.speak's "speak" segment must not reach that reply's
    on_start (it raised TypeError in Turn.sentence_started)."""
    p = FakePlayer(working=True)
    started, errors = await run_pipeline(p)
    p.on_segment_start("speak")  # what the speaker process reports for Brain.speak's line
    await asyncio.sleep(0.05)
    assert started == [0, 1, 2]


def test_it_ends_with_the_brain_even_if_macos_never_lets_go_of_the_sound(tmp_path, monkeypatch):
    """Found after a test run: a speaker process without a brain, for two hours in a lock inside CoreAudio that it had asked to stop."""
    import os
    from pathlib import Path

    kind = (Path(__file__).parent / "no_hardware" / "sounddevice.py").read_text()
    (tmp_path / "sounddevice.py").write_text(kind + "\n\nOutputStream.stop = OutputStream.close = lambda self: threading.Event().wait()\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join((str(tmp_path), os.environ["PYTHONPATH"])))
    p = _speaker()
    proc = p._proc
    try:
        p._cmd.close()  # what it sees when the brain is gone
        assert _wait(lambda: proc.poll() is not None)
    finally:
        proc.kill()
        p.close()
