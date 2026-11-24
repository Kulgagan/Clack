"""Sentence chunker for streaming text-to-speech (BUILD.md 9.2). Pure.

First chunk: as soon as there are >= 4 words and a `, . ; : ! ?` boundary, or at
12 words. Later chunks: sentence boundaries (`. ! ?` + space or end), or 30 words.
Never splits inside numbers ("3.5", "1,000") or after common abbreviations.

This module has no Sidekick-specific imports so it can be reused.

Calls: re only.
Needs: nothing from other Sidekick files.
Used by: turn.py (splits the streaming reply into sentences; each chunk's idx
    ties tags and overlays to the sentence they belong to).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ABBREVIATIONS = {
    "e.g.", "i.e.", "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "st.", "vs.", "etc.",
    "approx.", "no.", "fig.", "inc.", "ltd.", "co.", "u.s.", "a.m.", "p.m.", "min.", "max.",
}

FIRST_BOUNDARY = set(",.;:!?")
SENTENCE_BOUNDARY = set(".!?")


@dataclass
class Chunk:
    """One piece of text to speak and its sentence index.

    Calls: nothing. Needs: nothing.
    """

    idx: int
    text: str


def _is_abbreviation(text: str, dot_index: int) -> bool:
    """Is the '.' at dot_index the end of an abbreviation or an initial?

    Calls: nothing. Needs: nothing from other files.
    """
    start = dot_index
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    word = text[start : dot_index + 1].lower().lstrip("(\"'")
    if word in ABBREVIATIONS:
        return True
    # single-letter initials like "J." (but not the word "I.")
    core = word[:-1]
    if len(core) == 1 and core.isalpha() and core != "i":
        return True
    # dotted acronyms like "u.s.a."
    if re.fullmatch(r"(?:[a-z]\.){2,}", word):
        return True
    return False


class SentenceChunker:
    """Streaming splitter: push text as it is generated, get speakable chunks back.

    Calls: _is_abbreviation. Needs: nothing from other files.
    """

    def __init__(self, first_min_words: int = 4, first_max_words: int = 12, max_words: int = 30) -> None:
        """Set the word limits for the first and later chunks. Calls: nothing. Needs: nothing."""
        self.first_min_words = first_min_words
        self.first_max_words = first_max_words
        self.max_words = max_words
        self.buf = ""
        self.next_idx = 0

    @property
    def pending_idx(self) -> int:
        """Index of the chunk that the next text will belong to.

        Calls: nothing. Needs: nothing; turn.py uses it to attach tags to sentences.
        """
        return self.next_idx

    def push(self, text: str) -> list[Chunk]:
        """Add generated text; return every chunk that is now complete.

        Calls: _try_cut. Needs: nothing from other files.
        """
        self.buf += text
        out = []
        while True:
            c = self._try_cut(final=False)
            if c is None:
                break
            out.append(c)
        return out

    def flush(self) -> list[Chunk]:
        """End of reply: cut what can be cut and emit the remainder as a final chunk.

        Calls: _try_cut, _emit. Needs: nothing from other files.
        """
        out = []
        while True:
            c = self._try_cut(final=True)
            if c is None:
                break
            out.append(c)
        rest = self.buf.strip()
        self.buf = ""
        if rest:
            out.append(self._emit(rest))
        return out

    def _emit(self, text: str) -> Chunk:
        """Make a Chunk with the next index. Calls: nothing. Needs: nothing."""
        c = Chunk(self.next_idx, text.strip())
        self.next_idx += 1
        return c

    def _try_cut(self, final: bool) -> Chunk | None:
        """Cut one chunk off the buffer at a valid boundary or the word cap, else None.

        Calls: _is_abbreviation, _emit. Needs: nothing from other files.
        """
        self.buf = self.buf.lstrip()
        if not self.buf:
            return None
        first = self.next_idx == 0
        boundaries = FIRST_BOUNDARY if first else SENTENCE_BOUNDARY
        min_words = self.first_min_words if first else 1
        max_words = self.first_max_words if first else self.max_words
        text = self.buf
        words_before = 0
        in_word = False
        for i, ch in enumerate(text):
            if ch.isspace():
                in_word = False
            elif not in_word:
                in_word = True
                words_before += 1
            if ch in boundaries:
                nxt = text[i + 1] if i + 1 < len(text) else None
                if nxt is None:
                    if not final:
                        return None  # wait: could be "3." + "5"
                    at_boundary = True
                else:
                    at_boundary = nxt.isspace() or nxt in "\"')"
                if not at_boundary:
                    continue
                if ch == "." and _is_abbreviation(text, i):
                    continue
                if words_before >= min_words:
                    end = i + 1
                    while end < len(text) and text[end] in "\"')":
                        end += 1
                    chunk, self.buf = text[:end], text[end:]
                    return self._emit(chunk)
            # word cap: cut at the whitespace after the max_words-th word
            if ch.isspace() and words_before >= max_words:
                chunk, self.buf = text[:i], text[i:]
                return self._emit(chunk)
        return None
