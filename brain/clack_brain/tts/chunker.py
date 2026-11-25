"""Sentence chunker for streaming text-to-speech (BUILD.md 9.2). Pure.

Every chunk is synthesized on its own and ends the way a finished sentence ends (falling pitch and
a pause), so a cut in the middle of a clause sounds like a misplaced full stop. Cuts therefore
follow the text's own pauses:
  First chunk: as soon as there are >= 4 words and a `, . ; : ! ?` boundary (fast first audio).
      Without one, past 14 words it cuts just before its last joining word ("and", "which",
      "because"...; at least 8 words in), and only at 24 words does it cut anyway.
  Later chunks: sentence boundaries (`. ! ?` + space or end). A sentence past 30 words is cut at
      its last `, ; :` (at least 8 words in), else just before its last joining word, else at 48.
Never splits inside numbers ("3.5", "1,000") or after common abbreviations.

This module has no Clack-specific imports so it can be reused.

Calls: re only.
Needs: nothing from other Clack files.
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
CLAUSE_MARKS = set(",;:")
CLAUSE_MIN_WORDS = 8  # a long sentence is cut at a comma only this far in, so neither half is a stub
# A long run with no punctuation is cut just before one of these, where speech pauses naturally.
JOINERS = frozenset("""
and but so or because which where while when whereas then that if although though until unless since
""".split())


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

    def __init__(self, first_min_words: int = 4, first_soft_words: int = 14, first_max_words: int = 24,
                 soft_words: int = 30, max_words: int = 48) -> None:
        """Set the word limits: the first chunk's minimum, then for the first and later chunks the
        length past which a natural break is looked for (soft) and the hard cap. Calls: nothing."""
        self.first_min_words = first_min_words
        self.first_soft_words = first_soft_words
        self.first_max_words = first_max_words
        self.soft_words = soft_words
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
        """Cut one chunk off the buffer at a valid boundary, else at a natural break once the chunk is
        long, else at the hard cap; None if none is reached yet.

        Calls: _is_abbreviation, _next_word, _emit. Needs: nothing from other files.
        """
        self.buf = self.buf.lstrip()
        if not self.buf:
            return None
        first = self.next_idx == 0
        boundaries = FIRST_BOUNDARY if first else SENTENCE_BOUNDARY
        min_words = self.first_min_words if first else 1
        soft = self.first_soft_words if first else self.soft_words
        hard = self.first_max_words if first else self.max_words
        text = self.buf
        words_before = 0
        in_word = False
        clause_end: int | None = None  # later chunks: just past the last usable , ; :
        joiner_at: int | None = None  # the space before the last joining word (at least CLAUSE_MIN_WORDS in)
        for i, ch in enumerate(text):
            if ch.isspace():
                in_word = False
            elif not in_word:
                in_word = True
                words_before += 1
            if ch in boundaries or (not first and ch in CLAUSE_MARKS):
                nxt = text[i + 1] if i + 1 < len(text) else None
                if nxt is None:
                    if not final:
                        return None  # wait: could be "3." + "5" or "1," + "000"
                    at_boundary = True
                else:
                    at_boundary = nxt.isspace() or nxt in "\"')"
                if not at_boundary or (ch == "." and _is_abbreviation(text, i)):
                    continue
                end = i + 1
                while end < len(text) and text[end] in "\"')":
                    end += 1
                if ch in boundaries and words_before >= min_words:
                    chunk, self.buf = text[:end], text[end:]
                    return self._emit(chunk)
                if ch in CLAUSE_MARKS and words_before >= CLAUSE_MIN_WORDS:
                    clause_end = end
            if not ch.isspace() or words_before < CLAUSE_MIN_WORDS:
                continue
            nw = self._next_word(text, i, final)
            joins = nw is not None and nw.lower().strip("\"'(") in JOINERS
            if joins and (i == 0 or not text[i - 1].isspace()):
                joiner_at = i
            if words_before >= soft:
                # a long chunk: break at its last comma, else before its last joining word,
                # else before the next one, else (no break at all) at the hard cap
                cut = clause_end if clause_end is not None else joiner_at
                if cut is None and words_before >= hard:
                    cut = i
                if cut is not None:
                    chunk, self.buf = text[:cut], text[cut:]
                    return self._emit(chunk)
        return None

    @staticmethod
    def _next_word(text: str, i: int, final: bool) -> str | None:
        """The whole word after position i, or None if it is still being written. Calls: nothing."""
        j = i
        while j < len(text) and text[j].isspace():
            j += 1
        k = j
        while k < len(text) and not text[k].isspace():
            k += 1
        if j == len(text) or (k == len(text) and not final):
            return None
        return text[j:k]
