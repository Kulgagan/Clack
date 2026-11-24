"""Streaming tag parser (BUILD.md 8.4, 9.1). Pure, no I/O.

The model's reply mixes spoken text with tags such as [POINT:x,y:label],
[CIRCLE:...], [CARD:title|body], [REMEMBER:profile:...], [SCENE3D:...] and
[TYPE]...[/TYPE] draft blocks. This parser splits the token stream into Text,
Tag and TypeBlock events as it arrives, parses tag arguments, and cleans text
for speech.

Calls: re only.
Needs: nothing from other Sidekick files (the tag grammar is in prompt/system_prompt.md).
Used by: turn.py (streaming parse of every reply), vision/ground.py and
    agents/loop.py (parse_all / parse_tag on short outputs).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TAG_NAMES = (
    "POINT", "CIRCLE", "ARROW", "HIGHLIGHT", "UNDERLINE", "CARD", "SCENE3D", "FOCUS3D",
    "REMEMBER", "FORGET", "SEEN", "AGENT",
)
VISUAL_TAGS = {"POINT", "CIRCLE", "ARROW", "HIGHLIGHT", "UNDERLINE"}
MAX_BRACKET = 600

_TAG_RE = re.compile(r"^\[\s*(" + "|".join(TAG_NAMES) + r")\s*:([^\]\n]*)\]$", re.IGNORECASE)
_TYPE_OPEN = "[TYPE]"
_TYPE_CLOSE = "[/TYPE]"


@dataclass
class Text:
    """Plain reply text (to be spoken). Calls: nothing. Needs: nothing."""

    text: str


@dataclass
class Tag:
    """A complete tag: upper-case name, raw argument string, and the original text.

    Calls: nothing. Needs: nothing.
    """

    name: str
    args: str
    raw: str


@dataclass
class TypeBlock:
    """The contents of a [TYPE]...[/TYPE] draft block. Calls: nothing. Needs: nothing."""

    text: str


Event = Text | Tag | TypeBlock


def _could_be_tag(buf: str) -> bool:
    """Is `buf` (starting with '[') still a possible prefix of a tag or [TYPE]?

    Calls: nothing. Needs: nothing from other files.
    """
    body = buf[1:].upper().lstrip()
    if not body:
        return len(buf) < 4
    name = re.match(r"^[A-Z0-9]*", body).group(0)
    rest = body[len(name) :]
    if not rest:
        return any(n.startswith(name) for n in TAG_NAMES + ("TYPE",))
    if name in TAG_NAMES:
        r = rest.lstrip()
        return r == "" or r.startswith(":")
    return False


class ThinkStripper:
    """Removes <think>...</think> spans from a token stream (defensive).

    Calls: nothing. Needs: nothing; thinking is normally disabled in models.toml.
    """

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        """Start outside a think span. Calls: nothing. Needs: nothing."""
        self.buf = ""
        self.inside = False

    def feed(self, chunk: str) -> str:
        """Return the visible part of a chunk, holding back a possible partial tag.

        Calls: nothing. Needs: nothing.
        """
        self.buf += chunk
        out = []
        while self.buf:
            if self.inside:
                i = self.buf.find(self.CLOSE)
                if i < 0:
                    # keep a tail that could be the start of </think>
                    keep = len(self.CLOSE) - 1
                    self.buf = self.buf[-keep:] if len(self.buf) > keep else self.buf
                    return "".join(out)
                self.buf = self.buf[i + len(self.CLOSE) :]
                self.inside = False
            else:
                i = self.buf.find(self.OPEN)
                if i < 0:
                    # flush everything except a possible partial "<think" tail
                    tail = 0
                    for k in range(min(len(self.OPEN) - 1, len(self.buf)), 0, -1):
                        if self.OPEN.startswith(self.buf[-k:]):
                            tail = k
                            break
                    out.append(self.buf[: len(self.buf) - tail])
                    self.buf = self.buf[len(self.buf) - tail :]
                    return "".join(out)
                out.append(self.buf[:i])
                self.buf = self.buf[i + len(self.OPEN) :]
                self.inside = True
        return "".join(out)

    def flush(self) -> str:
        """End of stream: return held-back text (dropped if inside a think span).

        Calls: nothing. Needs: nothing.
        """
        if self.inside:
            self.buf = ""
            return ""
        out, self.buf = self.buf, ""
        return out


class TagParser:
    """Incremental parser: feed() text chunks, get Text/Tag/TypeBlock events.

    Calls: ThinkStripper, _could_be_tag. Needs: nothing from other files.
    """

    def __init__(self) -> None:
        """Start in TEXT state. Calls: ThinkStripper(). Needs: nothing."""
        self.state = "TEXT"
        self.buf = ""
        self.type_buf = ""
        self.think = ThinkStripper()

    def feed(self, chunk: str) -> list[Event]:
        """Feed a generated chunk and return the events it completes.

        Calls: ThinkStripper.feed, _process. Needs: nothing.
        """
        return self._process(self.think.feed(chunk))

    def _process(self, chunk: str) -> list[Event]:
        """State machine over characters: TEXT, BRACKET (maybe a tag), TYPE_BLOCK.

        Calls: _could_be_tag. Needs: nothing.
        """
        events: list[Event] = []
        text_acc: list[str] = []

        def flush_text() -> None:
            """Emit accumulated plain text as one Text event. Calls: nothing. Needs: nothing."""
            if text_acc:
                events.append(Text("".join(text_acc)))
                text_acc.clear()

        for ch in chunk:
            if self.state == "TEXT":
                if ch == "[":
                    flush_text()
                    self.state = "BRACKET"
                    self.buf = "["
                else:
                    text_acc.append(ch)
            elif self.state == "BRACKET":
                if ch == "\n":
                    text_acc.append(self.buf + ch)
                    self.buf = ""
                    self.state = "TEXT"
                    continue
                if ch == "[":
                    # a new bracket starts; the old one was literal text
                    text_acc.append(self.buf)
                    flush_text()
                    self.buf = "["
                    continue
                self.buf += ch
                if ch == "]":
                    if self.buf.upper() == _TYPE_OPEN:
                        self.state = "TYPE_BLOCK"
                        self.type_buf = ""
                        self.buf = ""
                        continue
                    m = _TAG_RE.match(self.buf)
                    if m:
                        events.append(Tag(m.group(1).upper(), m.group(2).strip(), self.buf))
                    else:
                        text_acc.append(self.buf)
                    self.buf = ""
                    self.state = "TEXT"
                    continue
                if len(self.buf) > MAX_BRACKET or not _could_be_tag(self.buf):
                    text_acc.append(self.buf)
                    self.buf = ""
                    self.state = "TEXT"
            elif self.state == "TYPE_BLOCK":
                self.type_buf += ch
                if self.type_buf.upper().endswith(_TYPE_CLOSE):
                    events.append(TypeBlock(self.type_buf[: -len(_TYPE_CLOSE)].strip("\n")))
                    self.type_buf = ""
                    self.state = "TEXT"
        flush_text()
        return events

    def finish(self) -> list[Event]:
        """End of reply: flush buffers (an unclosed bracket becomes text, an unclosed TYPE a block).

        Calls: ThinkStripper.flush, _process. Needs: nothing.
        """
        events = self._process(self.think.flush())
        if self.state == "BRACKET" and self.buf:
            events.append(Text(self.buf))
        elif self.state == "TYPE_BLOCK":
            events.append(TypeBlock(self.type_buf.strip("\n")))
        self.buf = ""
        self.type_buf = ""
        self.state = "TEXT"
        return events


def parse_all(text: str) -> list[Event]:
    """Parse a complete string in one go. Calls: TagParser. Needs: nothing."""
    p = TagParser()
    return p.feed(text) + p.finish()


def strip_tags(text: str) -> str:
    """Text with all tags and TYPE blocks removed (for history and logs).

    Calls: parse_all. Needs: nothing.
    """
    out = []
    for ev in parse_all(text):
        if isinstance(ev, Text):
            out.append(ev.text)
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


# ----------------------------------------------------------------- arguments
_NUM = r"-?\d+(?:\.\d+)?"


@dataclass
class ParsedTag:
    """A tag's typed fields: numbers and label, card title/body, memory kind/text, AX reference.

    Calls: nothing. Needs: nothing.
    """

    name: str
    numbers: list[float] = field(default_factory=list)
    label: str = ""
    title: str = ""
    body: str = ""
    kind: str = ""  # REMEMBER/FORGET: profile | volatile
    text: str = ""  # free text tags
    ax_ref: int | None = None  # POINT:#12
    raw: str = ""


def _split_numbers(args: str, n: int) -> tuple[list[float], str] | None:
    """Parse `n` numbers separated by commas or spaces, then an optional ':label'.

    Calls: nothing. Needs: nothing from other files.
    """
    s = args.strip()
    nums: list[float] = []
    pos = 0
    pat = re.compile(r"\s*(" + _NUM + r")\s*")
    for i in range(n):
        m = pat.match(s, pos)
        if not m:
            return None
        nums.append(float(m.group(1)))
        pos = m.end()
        if i < n - 1:
            if pos < len(s) and s[pos] == ",":
                pos += 1
            elif pos > 0 and s[pos - 1].isspace():
                pass  # space separated
            else:
                return None
    rest = s[pos:].strip()
    if rest.startswith(":"):
        rest = rest[1:].strip()
    elif rest.startswith(","):
        rest = rest[1:].strip()
    elif rest and re.match(_NUM, rest):
        return None  # more numbers than expected is fine for boxes? treat as malformed
    return nums, rest


def parse_tag(tag: Tag) -> ParsedTag | None:
    """Turn a raw Tag into typed fields. Returns None (and logs) if malformed.

    Calls: _split_numbers. Needs: nothing; coordinates stay in model space
        (turn.py converts them with vision/coords.py).
    """
    name, args = tag.name, tag.args
    out = ParsedTag(name=name, raw=tag.raw)
    if name in ("POINT", "ARROW"):
        m = re.match(r"^\s*#(\d+)\s*(?::\s*(.*))?$", args)
        if name == "POINT" and m:
            out.ax_ref = int(m.group(1))
            out.label = (m.group(2) or "").strip()
            return out
        r = _split_numbers(args, 2)
        if r is None:
            log.info("tag_malformed %s", tag.raw)
            return None
        out.numbers, out.label = r
        return out
    if name in ("CIRCLE", "HIGHLIGHT", "UNDERLINE"):
        r = _split_numbers(args, 4)
        if r is None:
            log.info("tag_malformed %s", tag.raw)
            return None
        out.numbers, out.label = r
        return out
    if name == "CARD":
        title, sep, body = args.partition("|")
        out.title, out.body = title.strip(), body.strip()
        if not sep:
            out.title, out.body = "", args.strip()
        return out
    if name in ("REMEMBER", "FORGET"):
        kind, sep, text = args.partition(":")
        k = kind.strip().lower()
        if sep and k in ("profile", "volatile"):
            out.kind, out.text = k, text.strip()
        else:
            out.kind, out.text = "volatile", args.strip()
        if not out.text:
            return None
        return out
    out.text = args.strip()
    return out


# ------------------------------------------------------------ speech sanitizer
_URL_RE = re.compile(r"(https?://\S+|www\.\S+)")


def sanitize_for_speech(text: str) -> str:
    """Make model text safe to speak: no markdown, no URLs, no em dashes.

    Calls: nothing. Needs: nothing; applied by turn.py before text goes to TTS.
    """
    t = _URL_RE.sub("the link", text)
    t = re.sub(r"(?m)^\s*[-*+]\s+", "", t)  # leading list bullets
    t = t.replace("—", ", ").replace("–", ", ")
    t = re.sub(r"[*#`]", "", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()
