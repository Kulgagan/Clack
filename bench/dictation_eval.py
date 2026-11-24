"""Dictation eval (BUILD.md 20.5): WER raw vs cleaned, added words (must be 0), latency.

The doc's set is 20 utterances the owner records (stored locally, gitignored)
in bench/fixtures/dictation/: <name>.wav (16 kHz mono) + <name>.txt (reference).
If that folder is empty, a synthetic stand-in set is used: Kokoro speaks
scripted utterances that include fillers and false starts.

Usage: uv run --project brain python bench/dictation_eval.py
"""

from __future__ import annotations

import asyncio
import json
import re
import statistics
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from sidekick_brain.dictation.cleanup import clean_text
from sidekick_brain.dictation.guards import choose, words
from sidekick_brain.llm.factory import make_engine
from sidekick_brain.llm.profiles import load_models_config, sampling_for_role
from sidekick_brain.mlx_worker import PRIO_AUDIO, MLXWorker
from sidekick_brain.stt.parakeet import ParakeetSTT

FIXTURES = Path(__file__).parent / "fixtures" / "dictation"
RESULTS = Path(__file__).parent / "results"

# (spoken text with fillers, reference the user meant to write)
SYNTHETIC = [
    ("um so I think we should move the meeting to Thursday afternoon", "So I think we should move the meeting to Thursday afternoon."),
    ("can you uh send me the latest version of the slides", "Can you send me the latest version of the slides?"),
    ("the build failed again because the cache was like corrupted", "The build failed again because the cache was corrupted."),
    ("I'll be there in ten minutes sorry I'm running late", "I'll be there in ten minutes, sorry, I'm running late."),
    ("please review the pull request before you uh merge it", "Please review the pull request before you merge it."),
    ("we need to we need to fix the login bug first", "We need to fix the login bug first."),
    ("thanks for the update you know it really helps", "Thanks for the update, it really helps."),
    ("let's grab lunch at noon tomorrow if that works for you", "Let's grab lunch at noon tomorrow if that works for you."),
    ("the quarterly numbers look um better than expected", "The quarterly numbers look better than expected."),
    ("remind me to call the dentist on Monday morning", "Remind me to call the dentist on Monday morning."),
    ("I sent the invoice to the client yesterday afternoon", "I sent the invoice to the client yesterday afternoon."),
    ("could you uh double check the numbers in the second table", "Could you double check the numbers in the second table?"),
    ("so the main issue is that the API times out after thirty seconds", "So the main issue is that the API times out after thirty seconds."),
    ("happy birthday hope you have a great day", "Happy birthday, hope you have a great day!"),
    ("I think the design looks good but the font is a bit small", "I think the design looks good but the font is a bit small."),
    ("um we should probably update the documentation too", "We should probably update the documentation too."),
    ("the train was delayed so I missed the first part of the talk", "The train was delayed so I missed the first part of the talk."),
    ("can we push the release to next week", "Can we push the release to next week?"),
    ("I like the new layout it feels cleaner", "I like the new layout, it feels cleaner."),
    ("let me know if you need anything else from me", "Let me know if you need anything else from me."),
]


def norm_words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", s.lower())


def wer(ref: str, hyp: str) -> float:
    r, h = norm_words(ref), norm_words(hyp)
    d = np.zeros((len(r) + 1, len(h) + 1), dtype=int)
    d[:, 0] = range(len(r) + 1)
    d[0, :] = range(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r), len(h)] / max(1, len(r))


def added_words(raw: str, cleaned: str) -> int:
    """Words in the cleaned text that are not in the raw transcript (must be 0)."""
    raw_set = set(norm_words(raw))
    return sum(1 for w in norm_words(cleaned) if w not in raw_set)


def load_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        if w.getframerate() != 16000:
            from scipy.signal import resample_poly

            a = resample_poly(a, 16000, w.getframerate()).astype(np.float32)
    return a


async def main() -> None:
    worker = MLXWorker()
    cfg = load_models_config()
    spec = cfg.models["qwen3_5_2b"]
    eng = make_engine(spec, worker)
    await eng.load()
    stt = ParakeetSTT(runner=lambda fn: worker.run(fn, PRIO_AUDIO))
    await stt.load()
    items: list[tuple[str, np.ndarray, str]] = []
    wavs = sorted(FIXTURES.glob("*.wav")) if FIXTURES.exists() else []
    source = "owner recordings"
    if wavs:
        for w in wavs:
            items.append((w.stem, load_wav(w), w.with_suffix(".txt").read_text().strip()))
    else:
        source = "synthetic (Kokoro-spoken stand-in set)"
        from scipy.signal import resample_poly

        from sidekick_brain.tts.kokoro import KokoroTTS

        tts = KokoroTTS(runner=lambda fn: worker.run(fn, PRIO_AUDIO))
        await tts.load()
        for i, (spoken, ref) in enumerate(SYNTHETIC):
            a = await tts.synthesize(spoken, speed=1.05)
            items.append((f"syn{i:02d}", resample_poly(a, 2, 3).astype(np.float32), ref))
    rows = []
    for name, audio, ref in items:
        t0 = time.monotonic()
        raw = await stt.transcribe(audio)
        t1 = time.monotonic()
        cleaned = None
        if len(words(raw)) >= 4:
            cleaned = await clean_text(eng, raw, vocab=[], app_name="Notes", sampling=sampling_for_role(spec, "cleanup"))
        t2 = time.monotonic()
        final, used, reason = choose(raw, cleaned)
        rows.append({
            "name": name, "ref": ref, "raw": raw, "cleaned": cleaned, "final": final, "used_cleanup": used, "guard": reason,
            "wer_raw": wer(ref, raw), "wer_final": wer(ref, final), "added_words": added_words(raw, final),
            "stt_ms": round((t1 - t0) * 1000), "cleanup_ms": round((t2 - t1) * 1000), "total_ms": round((t2 - t0) * 1000),
        })
        print(json.dumps(rows[-1]), flush=True)
    summary = {
        "source": source, "n": len(rows),
        "wer_raw_mean": statistics.mean(r["wer_raw"] for r in rows),
        "wer_final_mean": statistics.mean(r["wer_final"] for r in rows),
        "added_words_total": sum(r["added_words"] for r in rows),
        "cleanup_used": sum(r["used_cleanup"] for r in rows),
        "release_to_text_ms_median": statistics.median(r["total_ms"] for r in rows),
        "cleanup_ms_median": statistics.median(r["cleanup_ms"] for r in rows),
        "stt_ms_median": statistics.median(r["stt_ms"] for r in rows),
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"dictation_{datetime.now().strftime('%Y%m%d-%H%M')}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    print(json.dumps(summary, indent=1))
    worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
