"""What may come next while the model writes an action, so that only actions that exist can be written.

A third of the act loop's wasted steps were menu commands no app has ("File > Rename...") and numbers that were not on the
screen. The model still chooses; what it chooses from is this screen: the known tags, the numbers of its things, its menu commands.
Text for a person or a field (TYPE, DONE, ASK, ...) stays free, and so does a thought before the action.

The lists put slips right; they do not overrule the model. When most of what it wants to write inside an action is not on the list
(less than WISH of it is), it is let go (Guide.release) and writes its wish, and the act loop answers what there is instead. Held to
the list it chose "View > Reload Page" six times to mute the Mac: it had wanted a command that menu does not have.

An action is a pattern of parts: a text, a list of texts, or FREE. At every token there are three cases (Guide.next):
  force   only one way to go on, and no choice in it (the rest of a name, the bracket after a whole menu command): written without asking
  only    a few ways: every token that begins one of them (and where free text starts, every token that goes on into it)
  ban     free text: every token but a few (a bracket in the wrong place, ending the reply inside a tag)

Calls: nothing (pure Python).
Needs: the tokenizer's vocabulary (Vocab).
Used by: act.py (builds a Guide for each reply), llm/mlx_engine.py (_generate), tests/test_guide.py.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

FREE = "free"  # any text up to the closing bracket
WISH = 0.3
_FEW = 16  # a list this short is written out behind the part before it, for tokens that reach across (" down")


def _byte_table() -> dict[int, int]:
    """The characters byte-level BPE vocabularies are written in -> the bytes they stand for (GPT-2's table). Calls: nothing."""
    plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
    rest = [b for b in range(256) if b not in plain]
    return {**{b: b for b in plain}, **{256 + n: b for n, b in enumerate(rest)}}


class Vocab:
    """The tokenizer's tokens as bytes, and which of them do not belong in free text. Built once per model (about 0.2 s). Calls: nothing."""

    def __init__(self, tokens: dict[str, int], ends: Iterable[int], special: Iterable[int] = ()) -> None:
        """tokens: tokenizer.get_vocab(); ends: tokens that end a reply; special: tokens that are no text at all."""
        table, ends = _byte_table(), sorted(ends)
        skip = {*ends, *special}
        self.of: dict[int, bytes] = {}
        for text, n in tokens.items():
            if n not in skip:
                try:
                    self.of[n] = text.translate(table).encode("latin-1")
                except UnicodeEncodeError:
                    pass  # not written in that table: an added token
        self.ids = {b: n for n, b in self.of.items()}
        self.longest = max(map(len, self.ids), default=0)
        self.ban = {
            "text": [n for n, b in self.of.items() if b"[" in b[:-1]],  # "[C" starts a tag past the point where the guide looks
            "arg": sorted({*(n for n, b in self.of.items() if b"[" in b or b"]" in b[:-1]), *ends}),
        }
        self._starting: dict[bytes, list[int]] = {}

    def beginning(self, ways: Iterable[bytes]) -> list[int]:
        """Every token that begins one of these texts, or is all of it. Calls: nothing."""
        return sorted({n for w in ways for k in range(1, min(len(w), self.longest) + 1) if (n := self.ids.get(w[:k])) is not None})

    def starting(self, text: bytes) -> list[int]:
        """Every token that is `text` and then goes on as free text (" Ada", ":no"). Kept: " " is a third of all tokens. Calls: nothing."""
        if text not in self._starting:
            bad = set(self.ban["arg"])
            self._starting[text] = [n for n, b in self.of.items() if b.startswith(text) and n not in bad]
        return self._starting[text]


@dataclass(frozen=True)
class Next:
    """What may come now: kind is force, only or ban (see the file header). Calls: nothing."""

    kind: str
    text: bytes = b""  # force: this
    ids: tuple[int, ...] = ()  # only: one of these
    start: bytes = b""  # only: or any token that starts with this, where free text begins
    ban: str = ""  # ban: "text" or "arg"


class Guide:
    """Follows one reply. feed() what was written, next() says what may follow. Calls: nothing."""

    def __init__(self, patterns: Iterable[tuple], opener: str = "Action:") -> None:
        """patterns: the actions there are, e.g. ("[CLICK:#", ["1", "12"], "]"), ("[DONE:", FREE, "]"). After `opener` nothing but an
        action may follow."""
        self.patterns = [tuple([x.encode() for x in p] if isinstance(p, list) else p if p is FREE else p.encode() for p in pat) for pat in patterns]
        self.opener = opener.encode()
        self.tag: bytes | None = None  # from the bracket on, while one is open
        self.loose = False  # let go: the rest of this action is free text
        self.tail = b""  # the last few bytes of free text

    def feed(self, written: bytes) -> None:
        """Take in what was written. Calls: nothing."""
        for i in range(len(written)):
            c = written[i : i + 1]
            if self.tag is not None:
                self.tag += c
                if c == b"]":
                    self.tag, self.tail, self.loose = None, b"", False
            elif c == b"[":
                self.tag = c
            else:
                self.tail = (self.tail + c)[-len(self.opener):]

    def release(self) -> None:
        """What the model wants is not on the list: the rest of this action is its own words. Calls: nothing."""
        self.loose = True

    @property
    def inside(self) -> bool:
        """Is the name of the action complete? From there on the lists may be left; the names themselves are fixed. Calls: nothing."""
        return self.tag is not None and (b":" in self.tag or any(p[0].startswith(self.tag + b":") for p in self.patterns))

    def next(self, vocab: Vocab) -> Next:
        """What may come now. Calls: _ways, Vocab.beginning."""
        if self.loose:
            return Next("ban", ban="arg")
        if self.tag is None:
            return Next("force", b" [") if self.tail == self.opener else Next("ban", ban="text")
        found = [w for pat in self.patterns for w in _ways(pat, self.tag)]
        # What fits a list is not free text as well: "[TYPE:#4" is field 4, not the words "#4".
        found = [w for w in found if w is not INSIDE] or found
        ways = [w.text for w in found if w is not INSIDE]
        if not ways or b"" in ways:  # free text goes on, or starts here
            return Next("ban", ban="arg")
        names = {w.split(b":")[0] for w in ways}
        if not self.inside and len(names) == 1:
            return Next("force", names.pop())
        # Nothing is written ahead even when there is one way left: only then does it show that the model wanted something else (WISH).
        # A bracket after "#2" that was simply added pressed button 2 when it was about to write "#23", which was not there.
        if all(w == b"]" for w in ways) and not self.tag[-1:].isdigit():
            return Next("force", b"]")
        return Next("only", ids=tuple(vocab.beginning(ways)), start=next((w.text for w in found if w.free), b""))


@dataclass(frozen=True)
class _Way:
    """One way to go on: `text`, and whether free text follows right behind it. Calls: nothing."""

    text: bytes
    free: bool = False


INSIDE = _Way(b"", True)  # in the middle of free text


def _ways(parts: tuple, done: bytes) -> Iterator[_Way]:
    """How a pattern can go on after `done`. Calls: _spell."""
    if not parts:
        return
    head, rest = parts[0], parts[1:]
    if head is FREE:
        yield INSIDE if done else _Way(b"", True)
        return
    for a in head if isinstance(head, list) else (head,):
        if done.startswith(a):
            if rest:
                yield from _ways(rest, done[len(a):])
        elif a.startswith(done):
            yield from _spell(a[len(done):], rest)


def _spell(text: bytes, rest: tuple) -> Iterator[_Way]:
    """`text` with what must follow it, as far as that is a few texts. Calls: itself."""
    if rest and isinstance(rest[0], bytes):
        yield from _spell(text + rest[0], rest[1:])
    elif rest and isinstance(rest[0], list) and len(rest[0]) <= _FEW:
        for a in rest[0]:
            yield from _spell(text + a, rest[1:])
    else:
        yield _Way(text, bool(rest) and rest[0] is FREE)
