"""Parakeet sessions without the model: live partials (dictation) vs none (talk turns)."""

import asyncio

import numpy as np

from clack_brain.prompt import builder
from clack_brain.stt import parakeet
from clack_brain.stt.parakeet import ParakeetSession


class FakeSTT:
    """Stands in for ParakeetSTT: counts transcriptions, says how many seconds it heard."""

    sample_rate = 16000

    def __init__(self):
        self.calls = 0

    async def runner(self, fn):
        return fn()

    def _transcribe_sync(self, audio):
        self.calls += 1
        return f"{len(audio) / self.sample_rate:.0f}s"


def speech(seconds: float) -> list[bytes]:
    """20 ms PCM16 frames: a loud tone with short pauses (the silence guard measures against the pauses)."""
    n = int(seconds * 50)
    t = np.arange(320) / 16000
    loud = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2").tobytes()
    quiet = np.zeros(320, dtype="<i2").tobytes()
    return [quiet if i % 5 < 2 else loud for i in range(n)]


async def feed_all(session, frames, every=50):
    for i, f in enumerate(frames):
        await session.feed(f)
        if i % every == 0:
            await asyncio.sleep(0)  # let background work run, as the event loop would


def test_talk_sessions_do_no_partial_transcriptions():
    async def go():
        stt = FakeSTT()
        s = ParakeetSession(stt, on_partial=None, partial_interval_s=0.0)
        await feed_all(s, speech(6))
        during = stt.calls
        res = await s.finalize()
        return during, stt.calls, res

    during, total, res = asyncio.run(go())
    assert during == 0 and total == 1  # only the final pass
    assert res.text == "6s" and not res.empty


def test_dictation_sessions_still_get_partials():
    async def go():
        stt = FakeSTT()
        seen = []
        s = ParakeetSession(stt, on_partial=seen.append, partial_interval_s=0.0)
        await feed_all(s, speech(3))
        await asyncio.sleep(0.01)
        return seen

    assert asyncio.run(go())


def test_long_talk_audio_is_still_committed_while_recording():
    async def go(monkey_max):
        stt = FakeSTT()
        old = parakeet.SEGMENT_MAX_S
        parakeet.SEGMENT_MAX_S = monkey_max
        try:
            s = ParakeetSession(stt, on_partial=None, partial_interval_s=0.0)
            await feed_all(s, speech(7), every=10)
            await asyncio.sleep(0.01)
            committed_early = len(s.committed_text)
            res = await s.finalize()
        finally:
            parakeet.SEGMENT_MAX_S = old
        return committed_early, res

    committed_early, res = asyncio.run(go(2.0))
    assert committed_early >= 2  # segments went in during recording, not all at release
    assert res.text and not res.empty


def test_stable_prefix_is_the_prompt_before_the_memory():
    l1 = builder.build_l1(coord_format="norm1000", image_size=None, profile_md="- likes tea", volatile_md="",
                          daily=[]).text()
    other = builder.build_l1(coord_format="norm1000", image_size=None, profile_md="- likes coffee\n- lives in Oslo",
                             volatile_md="- a report", daily=["2026-11-24: notes"]).text()
    p = builder.stable_prefix(l1)
    assert p and l1.startswith(p) and other.startswith(p)
    assert "likes tea" not in p and builder.MEMORY_HEADING not in p
    assert builder.stable_prefix("no memory section here") is None


def test_the_prompts_example_points_are_written_in_the_models_coordinate_format():
    def heart(fmt, size=None):
        l1 = builder.build_l1(coord_format=fmt, image_size=size, profile_md="", volatile_md="", daily=[]).text()
        assert "{@" not in l1
        return l1[l1.rfind("[POINT:", 0, l1.find(":Heart]")):l1.find(":Heart]")]

    assert heart("norm1000") == "[POINT:500,130"
    assert heart("norm1") == "[POINT:0.500,0.130"
    assert heart("image_px", (1024, 672)) == "[POINT:512,87"
