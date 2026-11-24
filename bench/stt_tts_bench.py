"""Parakeet finalize latency and Kokoro time to first audio (BUILD.md 20.5).

Test speech is synthesized with Kokoro (so no recordings are needed), resampled
to 16 kHz and streamed into Parakeet in 20 ms frames.

Usage: uv run --project brain python bench/stt_tts_bench.py
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from sidekick_brain.mlx_worker import PRIO_AUDIO, MLXWorker
from sidekick_brain.stt.parakeet import ParakeetSTT
from sidekick_brain.tts.kokoro import KokoroTTS

RESULTS = Path(__file__).parent / "results"

CLIPS = {
    "3s": "Where do I turn on Night Shift?",
    "10s": (
        "Can you show me how to export this spreadsheet as a PDF, and then tell me "
        "where the file ends up so I can attach it to an email for my team."
    ),
}
FIRST_CHUNKS = ["Sure, open the Displays settings,", "It's the blue Export button at the top right."]


def wer(ref: str, hyp: str) -> float:
    import re

    r = re.findall(r"[a-z0-9']+", ref.lower())
    h = re.findall(r"[a-z0-9']+", hyp.lower())
    d = np.zeros((len(r) + 1, len(h) + 1), dtype=int)
    d[:, 0] = range(len(r) + 1)
    d[0, :] = range(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r), len(h)] / max(1, len(r))


async def main():
    worker = MLXWorker()
    run = lambda fn: worker.run(fn, PRIO_AUDIO)  # noqa: E731
    tts = KokoroTTS(runner=run)
    stt = ParakeetSTT(runner=run)
    t = time.monotonic(); await tts.load(); tts_load = time.monotonic() - t
    t = time.monotonic(); await stt.load(); stt_load = time.monotonic() - t
    out = {"tts_load_s": tts_load, "stt_load_s": stt_load, "clips": {}, "tts_first_chunk": []}

    for text in FIRST_CHUNKS:
        times = []
        for _ in range(3):
            t = time.monotonic()
            audio = await tts.synthesize(text)
            times.append(time.monotonic() - t)
        out["tts_first_chunk"].append({
            "text": text, "synth_ms_median": statistics.median(times) * 1000,
            "audio_s": len(audio) / tts.sample_rate,
        })

    for name, text in CLIPS.items():
        audio24 = await tts.synthesize(text, speed=0.95)
        audio16 = resample_poly(audio24, 2, 3).astype(np.float32)
        pcm = (np.clip(audio16, -1, 1) * 32767).astype("<i2")
        # pad with 300 ms silence at both ends like a real push-to-talk clip
        pad = np.zeros(4800, dtype="<i2")
        pcm = np.concatenate([pad, pcm, pad])
        frames = [pcm[i : i + 320].tobytes() for i in range(0, len(pcm), 320)]
        fin_ms, feed_ms, texts = [], [], []
        partials = []
        for _ in range(3):
            sess = stt.start_session(on_partial=partials.append, partial_interval_s=1.0)
            t = time.monotonic()
            for f in frames:  # real-time pacing so background partials can run
                await sess.feed(f)
                await asyncio.sleep(0.02)
            feed_ms.append((time.monotonic() - t) * 1000 - len(frames) * 20)
            t = time.monotonic()
            res = await sess.finalize()
            fin_ms.append((time.monotonic() - t) * 1000)
            texts.append(res.text)
        t = time.monotonic()
        offline = await stt.transcribe(pcm.astype(np.float32) / 32768)
        offline_ms = (time.monotonic() - t) * 1000
        out["clips"][name] = {
            "audio_s": len(pcm) / 16000,
            "finalize_ms_median": statistics.median(fin_ms),
            "feed_overhead_ms": statistics.median(feed_ms),
            "partials_seen": len(partials),
            "stream_text": texts[-1],
            "stream_wer": wer(text, texts[-1]),
            "offline_ms": offline_ms,
            "offline_text": offline,
            "offline_wer": wer(text, offline),
        }
    RESULTS.mkdir(exist_ok=True)
    p = RESULTS / f"stt_tts_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    p.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
