"""Shape each synthesized sentence's edges and time its words (pure numpy, no model).

Kokoro pads every piece of audio with about 0.3 s of silence before the voice and 0.5 s after it,
so two chunks played back to back had 0.8 s of dead air between them: twice a natural pause after a
sentence, five times a comma's, and the first sentence started 0.3 s late. Here each chunk's silence
is cut back to what its last character asks for: a sentence pause after . ! ?, a short one after
, ; : and almost none where a long sentence had to be cut. Short fades keep the cuts click-free.

Word timings: Kokoro predicts how long every token lasts (start_ts per token); word_starts maps
those onto the caption's own words so the shell can page captions and light words as they are said.

Calls: numpy.
Needs: nothing from other Clack files.
Used by: tts/kokoro.py (synthesize_timed); brain/tests/test_tts_edges.py.
"""

from __future__ import annotations

import numpy as np

FRAME_S = 0.01
LEAD_KEEP_S = 0.05  # before the first voiced frame: room for a soft onset ("h", "f")
TRAIL_KEEP_S = {"sentence": 0.26, "clause": 0.14, "open": 0.05}  # after the last voiced frame
FADE_S = 0.008
REL_THRESHOLD = 0.04  # a frame is voiced above this share of the loudest frame's RMS
ABS_THRESHOLD = 0.003


def ending(text: str) -> str:
    """How a chunk of text ends: "sentence" (. ! ?), "clause" (, ; : or a dash) or "open". Calls: nothing."""
    t = text.rstrip().rstrip("\"')]")
    if t[-1:] in ".!?…":
        return "sentence"
    if t[-1:] in ",;:—–-":
        return "clause"
    return "open"


def voiced_span(audio: np.ndarray, sr: int) -> tuple[int, int] | None:
    """First and last sample of the voiced part (10 ms frames above the threshold), or None if silent.
    Calls: numpy."""
    n = max(1, int(sr * FRAME_S))
    frames = len(audio) // n
    if frames == 0:
        return None
    rms = np.sqrt(np.mean(audio[: frames * n].reshape(frames, n) ** 2, axis=1))
    thr = max(ABS_THRESHOLD, REL_THRESHOLD * float(rms.max()))
    on = np.nonzero(rms > thr)[0]
    if len(on) == 0:
        return None
    return int(on[0]) * n, min(len(audio), (int(on[-1]) + 1) * n)


def shape(audio: np.ndarray, sr: int, end: str) -> tuple[np.ndarray, float]:
    """The chunk with its silence cut to LEAD_KEEP_S before and TRAIL_KEEP_S[end] after the voice,
    faded at both cuts; and how many seconds were cut from the start (to shift word timings).
    Calls: voiced_span. Needs: mono float audio and the ending from `ending`."""
    span = voiced_span(audio, sr)
    if span is None:
        return audio, 0.0
    a, b = span
    start = max(0, a - int(sr * LEAD_KEEP_S))
    stop = min(len(audio), b + int(sr * TRAIL_KEEP_S.get(end, TRAIL_KEEP_S["open"])))
    out = np.array(audio[start:stop], dtype=np.float32, copy=True)
    f = min(int(sr * FADE_S), len(out) // 4)
    if f > 0:
        ramp = np.linspace(0.0, 1.0, f, dtype=np.float32)
        if start > 0:
            out[:f] *= ramp
        if stop < len(audio):
            out[-f:] *= ramp[::-1]
    return out, start / sr


def word_starts(text: str, tokens: list[tuple[str, float]], shift_s: float = 0.0) -> list[int]:
    """When each whitespace-separated word of `text` starts, in ms from the start of the (shaped) audio.

    tokens are Kokoro's (token text, start seconds), in order; punctuation tokens are skipped. Each word
    takes the start of the first token found inside it; words no token matched are filled in between
    their neighbours, so the list always has one non-decreasing time per word.
    Calls: nothing. Needs: the exact text that was synthesized.
    """
    words: list[tuple[int, int]] = []  # character span of each word
    i = 0
    for w in text.split():
        j = text.index(w, i)
        words.append((j, j + len(w)))
        i = j + len(w)
    if not words:
        return []
    found: list[float | None] = [None] * len(words)
    pos, k = 0, 0
    for tok, t in tokens:
        tok = tok.strip()
        if not tok or not any(c.isalnum() for c in tok) or t is None:
            continue
        j = text.find(tok, pos)
        if j < 0 or j - pos > 40:  # not in the text where expected: skip it rather than jump ahead
            continue
        pos = j + len(tok)
        while k < len(words) and words[k][1] <= j:
            k += 1
        if k < len(words) and found[k] is None:
            found[k] = max(0.0, t - shift_s)
    # fill the gaps: before the first known start use 0, between two known ones interpolate
    known = [(n, v) for n, v in enumerate(found) if v is not None]
    if not known:
        return [0] * len(words)
    out: list[float] = []
    for n in range(len(words)):
        if found[n] is not None:
            out.append(found[n])  # type: ignore[arg-type]
            continue
        before = next(((m, v) for m, v in reversed(known) if m < n), None)
        after = next(((m, v) for m, v in known if m > n), None)
        if before and after:
            out.append(before[1] + (after[1] - before[1]) * (n - before[0]) / (after[0] - before[0]))
        elif before:
            out.append(before[1])
        else:
            out.append(0.0)
    mono, last = [], 0.0
    for v in out:
        last = max(last, v)
        mono.append(int(round(last * 1000)))
    return mono
