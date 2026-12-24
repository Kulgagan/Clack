"""Speech flow: each chunk's edge silence shaped to how it ends, and word timings for the captions."""

import asyncio
from pathlib import Path

import numpy as np

from clack_brain.tts.edges import LEAD_KEEP_S, TRAIL_KEEP_S, ending, shape, voiced_span, word_starts
from clack_brain.tts.player import SpeechPipeline

SR = 24000


def chunk(lead_s=0.32, voice_s=1.0, trail_s=0.5):
    """Like a Kokoro chunk: silence, a voiced stretch, silence."""
    t = np.arange(int(voice_s * SR)) / SR
    voiced = (0.3 * np.sin(2 * np.pi * 180 * t)).astype(np.float32)
    return np.concatenate([np.zeros(int(lead_s * SR), np.float32), voiced, np.zeros(int(trail_s * SR), np.float32)])


def test_ending_reads_the_last_character():
    assert ending("The sun heats the water.") == "sentence"
    assert ending("That's a great question,") == "clause"
    assert ending('He said "stop!"') == "sentence"
    assert ending("where water moves around our") == "open"


def test_silence_is_cut_to_what_the_ending_asks_for():
    a = chunk()
    for end in ("sentence", "clause", "open"):
        out, cut = shape(a, SR, end)
        s, e = voiced_span(out, SR)
        assert abs(s / SR - LEAD_KEEP_S) < 0.015          # about 50 ms before the voice, not 320
        assert abs((len(out) - e) / SR - TRAIL_KEEP_S[end]) < 0.015
        assert abs(cut - (0.32 - LEAD_KEEP_S)) < 0.015    # what came off the front, to shift word times
    # a sentence pause plus the next chunk's lead: about 0.31 s between sentences instead of 0.82 s
    assert TRAIL_KEEP_S["sentence"] + LEAD_KEEP_S < 0.35 and TRAIL_KEEP_S["clause"] + LEAD_KEEP_S < 0.2


def test_shaping_keeps_the_voice_and_fades_the_cuts():
    a = chunk()
    out, _ = shape(a, SR, "sentence")
    assert np.isclose(np.abs(out).max(), np.abs(a).max(), atol=1e-3)  # nothing of the voice lost
    assert abs(out[0]) < 1e-6 and abs(out[-1]) < 1e-6  # fades: no click at the cuts
    silent = np.zeros(SR, np.float32)
    assert shape(silent, SR, "sentence")[0] is silent  # nothing voiced: left alone


def test_word_starts_follow_kokoro_tokens():
    text = "It's version 3.5, from March 14th, 2026."
    tokens = [("It's", 0.33), ("version", 0.55), ("3.5", 0.98), (",", 1.9), ("from", 2.14), ("March", 2.29),
              ("14th", 2.6), (",", 3.1), ("2026", 3.34), (".", 4.2)]
    ms = word_starts(text, tokens, shift_s=0.30)
    assert ms == [30, 250, 680, 1840, 1990, 2300, 3040]


def test_word_starts_fill_gaps_and_never_go_backwards():
    text = "one two three four five"
    ms = word_starts(text, [("one", 0.1), ("four", 0.7), ("three", 0.4)])  # "three" arrives out of order
    assert len(ms) == 5 and ms == sorted(ms) and ms[0] == 100
    assert word_starts("hello there", []) == [0, 0]


def test_pipeline_keeps_each_sentence_timing_for_the_captions():
    class TimedTTS:
        async def synthesize_timed(self, text, voice=None, speed=None):
            return np.zeros(2400, np.float32), [0, 120, 300][: len(text.split())], 100

    class Player:
        busy = False
        callbacks = 0
        on_segment_start = on_drained = None
        def enqueue(self, tag, audio): self.on_segment_start(tag); self.on_drained()
        def clear(self): pass

    async def go():
        started = []
        done = asyncio.Event()
        sp = SpeechPipeline(TimedTTS(), Player(), lambda i: started.append((i, sp.timings.get(i))), done.set)
        sp.say(0, "The sun heats.")
        sp.end()
        await asyncio.wait_for(done.wait(), 2)
        await asyncio.sleep(0.01)
        return started

    started = asyncio.run(go())
    assert started == [(0, ([0, 120, 300], 100))]


def test_british_voices_get_british_pronunciation():
    from clack_brain.tts.kokoro import KokoroTTS

    k = KokoroTTS()
    assert [k.lang_for(v) for v in ("bf_emma", "bf_isabella", "bm_george", "bm_lewis")] == ["b"] * 4
    assert [k.lang_for(v) for v in ("af_heart", "am_adam", "af_bella")] == ["a"] * 3


def test_a_long_path_to_the_speech_data_gets_a_copy_with_a_short_one(tmp_path, monkeypatch):
    """espeak-ng ends the process when its data has a path of more than 160 bytes (found by bench/first_launch.sh, in a deep folder)."""
    import espeakng_loader

    from clack_brain.tts import kokoro

    real = espeakng_loader.get_data_path()
    kokoro.short_speech_data()
    assert espeakng_loader.get_data_path() == real  # short enough here: nothing changes
    monkeypatch.setenv("CLACK_HOME", str(tmp_path / "home"))
    for name, text in (("x" * 170, "data"), ("z" * 170, "a newer version")):  # an update brings other data
        deep = tmp_path / name
        deep.mkdir()
        (deep / "phontab").write_text(text)
        monkeypatch.setattr(espeakng_loader, "get_data_path", lambda deep=deep: str(deep))
        kokoro.short_speech_data()
        short = Path(espeakng_loader.get_data_path())
        assert short == tmp_path / "home" / "speech-data" == short.resolve() and (short / "phontab").read_text() == text
