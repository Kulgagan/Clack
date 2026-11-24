"""Guards for LLM dictation cleanup (BUILD.md 15.4). Pure."""

from __future__ import annotations

import re
import unicodedata

FILLER_WORDS = {"um", "uh", "erm", "er", "ah", "hmm", "mm", "uhm", "umm"}
FILLER_PHRASES = ["you know", "i mean", "sort of", "kind of"]
WRAPPERS = (
    "here is", "here's", "sure", "cleaned text", "certainly", "okay, here", "ok, here", "the cleaned",
    "corrected text", "output:", "cleaned:",
)
TERMINAL_BUNDLES = {
    "com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable", "dev.warp.Warp",
    "com.mitchellh.ghostty", "net.kovidgoyal.kitty", "io.alacritty", "co.zeit.hyper",
}

_WORD_RE = re.compile(r"[\w']+", re.UNICODE)


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def remove_fillers(text: str) -> str:
    t = text
    for ph in FILLER_PHRASES:
        t = re.sub(rf"\b{re.escape(ph)}\b", " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\blike\b(?=\s*,)", " ", t, flags=re.IGNORECASE)  # "like," as filler
    t = " ".join(w for w in t.split() if w.lower().strip(",.!?") not in FILLER_WORDS)
    return t


_FILLER_RE = re.compile(r"(?i)(^|(?<=[\s,.;:!?]))(um+|uh+|uhm+|erm+|er)\b[,.]?\s*")


def drop_fillers(text: str) -> str:
    """Remove standalone um / uh / erm (never adds words). A sentence that started
    with a removed filler gets its first letter capitalized."""
    out = []
    pos = 0
    cap_next = False
    for m in _FILLER_RE.finditer(text):
        out.append(text[pos : m.start()])
        before = "".join(out).rstrip()
        if not before or before[-1] in ".!?":
            cap_next = True
        pos = m.end()
        rest = text[pos:]
        if cap_next and rest[:1].islower():
            text = text[:pos] + rest[0].upper() + rest[1:]
        cap_next = False
    out.append(text[pos:])
    return re.sub(r"\s{2,}", " ", "".join(out)).strip()


def strip_control(text: str) -> str:
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")


def replace_em_dash(text: str) -> str:
    t = re.sub(r"\s*—\s*", ", ", text)
    return re.sub(r",\s*,", ",", t)


def collapse_newlines(text: str) -> str:
    return re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", text)


def finalize(text: str, allow_newlines: bool = False) -> str:
    """Always applied before insertion."""
    t = strip_control(text.replace("\r\n", "\n").replace("\r", "\n"))
    if not allow_newlines:
        t = collapse_newlines(t)
        t = t.replace("\t", " ")
    t = replace_em_dash(t)
    if not allow_newlines:
        t = re.sub(r" {2,}", " ", t)
    return t.strip()


def check_cleanup(raw: str, cleaned: str) -> tuple[bool, str]:
    """Return (accept_cleaned, reason)."""
    c = cleaned.strip()
    if not c:
        return False, "empty"
    raw_words = len(words(raw))
    raw_core = len(words(remove_fillers(raw)))
    n = len(words(c))
    if n > raw_words + 3:
        return False, "too_long"
    if n < 0.6 * raw_core:
        return False, "too_short"
    low = c.lower()
    if any(low.startswith(w) for w in WRAPPERS) and not raw.lower().lstrip().startswith(low[:6]):
        return False, "wrapper"
    if len(c) >= 2 and c[0] in "\"'“" and c[-1] in "\"'”" and not (raw.strip()[:1] in "\"'“"):
        return False, "quoted"
    if "\n" in c or "\r" in c:
        return False, "newline"
    if re.search(r"<[^>]+>", c) or "[" in c:
        return False, "tag"
    return True, "ok"


def choose(raw: str, cleaned: str | None) -> tuple[str, bool, str]:
    """Pick cleaned or raw text, drop leftover fillers, finalize. Returns (text, used_cleaned, reason)."""
    if cleaned is None:
        return finalize(drop_fillers(raw)), False, "no_cleanup"
    ok, reason = check_cleanup(raw, cleaned)
    return finalize(drop_fillers(cleaned if ok else raw)), ok, reason


def is_terminal(bundle_id: str) -> bool:
    return bundle_id in TERMINAL_BUNDLES
