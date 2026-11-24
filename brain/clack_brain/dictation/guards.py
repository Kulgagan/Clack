"""Guards for LLM dictation cleanup (BUILD.md 15.4). Pure.

Decides whether the 2B's cleaned text can be trusted (no added words, no
wrappers, quotes, newlines or tags), removes leftover fillers deterministically
and normalizes text right before insertion.

Calls: re and unicodedata only.
Needs: nothing from other Sidekick files.
Used by: dictation/flow.py (choose, words), turn.py (finalize and is_terminal for
    [TYPE] drafts).
"""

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
    """Split text into word tokens (letters, digits, apostrophes).

    Calls: nothing. Needs: nothing from other files.
    """
    return _WORD_RE.findall(text)


def remove_fillers(text: str) -> str:
    """Remove filler words and phrases, used only to count "core" words for the length check.

    Calls: nothing. Needs: nothing from other files.
    """
    t = text
    for ph in FILLER_PHRASES:
        t = re.sub(rf"\b{re.escape(ph)}\b", " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\blike\b(?=\s*,)", " ", t, flags=re.IGNORECASE)  # "like," as filler
    t = " ".join(w for w in t.split() if w.lower().strip(",.!?") not in FILLER_WORDS)
    return t


_FILLER_RE = re.compile(r"(?i)(^|(?<=[\s,.;:!?]))(um+|uh+|uhm+|erm+|er)\b[,.]?\s*")


def drop_fillers(text: str) -> str:
    """Remove standalone um / uh / erm (never adds words). A sentence that started
    with a removed filler gets its first letter capitalized.

    Calls: nothing. Needs: nothing from other files.
    """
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
    """Remove control characters except newline and tab.

    Calls: unicodedata. Needs: nothing from other files.
    """
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")


def replace_em_dash(text: str) -> str:
    """Replace em dashes with commas. Calls: nothing. Needs: nothing from other files."""
    t = re.sub(r"\s*—\s*", ", ", text)
    return re.sub(r",\s*,", ",", t)


def collapse_newlines(text: str) -> str:
    """Turn every line break into a single space (so Terminal never receives Enter).

    Calls: nothing. Needs: nothing from other files.
    """
    return re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", text)


def finalize(text: str, allow_newlines: bool = False) -> str:
    """Always applied before insertion.

    Strips control characters, collapses newlines/tabs unless allowed, replaces em dashes.

    Calls: strip_control, collapse_newlines, replace_em_dash.
    Needs: allow_newlines from the caller (multi-line drafts outside terminals in turn.py).
    """
    t = strip_control(text.replace("\r\n", "\n").replace("\r", "\n"))
    if not allow_newlines:
        t = collapse_newlines(t)
        t = t.replace("\t", " ")
    t = replace_em_dash(t)
    if not allow_newlines:
        t = re.sub(r" {2,}", " ", t)
    return t.strip()


def check_cleanup(raw: str, cleaned: str) -> tuple[bool, str]:
    """Return (accept_cleaned, reason).

    Rejects empty, too long (more than 3 words added), too short (under 60% of
    the core words), wrapper phrases, added quotes, newlines and tags.

    Calls: words, remove_fillers. Needs: nothing from other files.
    """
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
    """Pick cleaned or raw text, drop leftover fillers, finalize. Returns (text, used_cleaned, reason).

    Calls: check_cleanup, drop_fillers, finalize.
    Needs: the raw transcript and the cleanup output (None if cleanup was skipped
        or timed out in dictation/cleanup.py).
    """
    if cleaned is None:
        return finalize(drop_fillers(raw)), False, "no_cleanup"
    ok, reason = check_cleanup(raw, cleaned)
    return finalize(drop_fillers(cleaned if ok else raw)), ok, reason


def is_terminal(bundle_id: str) -> bool:
    """True for terminal apps, where newlines are always collapsed.

    Calls: nothing. Needs: the frontmost app's bundle id from the shell.
    """
    return bundle_id in TERMINAL_BUNDLES
