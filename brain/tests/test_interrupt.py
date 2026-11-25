"""Interrupting a reply while it is still being spoken (barge-in with a new chord, or Esc).

The real TurnOrchestrator reply loop with a fake model, a fake voice and a fake speaker that keeps
"playing" until it is cleared, so the reply is in its speaking phase when the interrupt arrives.
"""

import asyncio
import json
import time
from pathlib import Path

import numpy as np

from clack_brain import protocol as P
from clack_brain.turn import Turn, TurnOrchestrator

FIXTURES = Path(__file__).parents[2] / "protocol" / "fixtures"
REPLY = "Open the Displays settings. Then turn on Night Shift at the bottom. It warms the colors at night."


class Engine:
    name = "fake"

    def __init__(self):
        self.cancelled = 0

    async def generate(self, conv, frag, params):
        for i in range(0, len(REPLY), 6):
            yield REPLY[i:i + 6]

    async def cancel(self, conv):
        self.cancelled += 1


class Conv:
    last_stats = None


class TTS:
    sample_rate = 24000

    async def synthesize(self, text, voice=None, speed=None):
        return np.zeros(2400, dtype=np.float32)


class Speaker:
    """Starts every segment at once and keeps it 'playing' (a healthy device) until cleared."""

    def __init__(self):
        self.q = []
        self.callbacks = 0
        self.on_segment_start = None
        self.on_drained = None
        self._alive = True

    @property
    def busy(self):
        return bool(self.q)

    def enqueue(self, tag, audio):
        self.q.append(tag)
        self.on_segment_start(tag)

    def clear(self):
        self.q.clear()


class MM:
    def __init__(self):
        self.tts = TTS()
        self.player = Speaker()

    def spec(self, role):
        return type("Spec", (), {"key": "fake"})()

    def sampling(self, role):
        return {}


class Brain:
    def __init__(self):
        self.models = MM()
        self.settings = type("S", (), {"get": lambda self, k, d=None: d})()
        self.sent: list = []
        self.agents = None

    async def send(self, m):
        self.sent.append(m)


def test_interrupt_while_speaking_returns_at_once_and_commits_the_turn():
    async def go():
        b = Brain()
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = Engine(), Conv()
        finished: list[Turn] = []

        async def finish(t, *a):
            finished.append(t)

        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)

        async def tick():  # the speaker keeps calling back, so the stall watchdog stays quiet
            while True:
                b.models.player.callbacks += 1
                await asyncio.sleep(0.05)

        ticker = asyncio.create_task(tick())
        t.gen_task = asyncio.create_task(o._generate(t, []))
        for _ in range(100):  # until the whole reply is written and its speech is playing
            await asyncio.sleep(0.01)
            if "t_gen_done" in t.metrics and t.spoken_idx >= 0:
                break
        assert "t_gen_done" in t.metrics and not t.reply_complete
        t0 = time.monotonic()
        await o.interrupt("new_turn", quiet=True)
        waited = time.monotonic() - t0
        await asyncio.sleep(0.05)
        ticker.cancel()
        return t, waited, finished

    t, waited, finished = asyncio.run(go())
    assert t.interrupted
    assert waited < 0.5, f"a new turn waited {waited:.1f}s for the interrupted reply"
    assert finished == [t]  # its history (with "(interrupted)") is committed now, not minutes later
