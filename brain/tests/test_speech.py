import asyncio
import threading

import numpy as np

from sidekick_brain.tts.player import SpeechPipeline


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


async def test_stalled_device_falls_back_to_captions():
    p = FakePlayer(working=False)
    started, errors = await run_pipeline(p)
    assert sorted(started) == [0, 1, 2]
    assert p.restarted and errors
