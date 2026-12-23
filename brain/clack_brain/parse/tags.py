"""Streaming tag parser (BUILD.md 8.4, 9.1). Pure, no I/O.

The model's reply mixes spoken text with tags such as [POINT:x,y:label],
[CIRCLE:...], [CARD:title|body], [REMEMBER:profile:...], [DIAGRAM:...], [MAP:...], [FOCUS:box],
[SCENE3D:...] and [TYPE]...[/TYPE] draft blocks. This parser splits the token stream into Text,
Tag and TypeBlock events as it arrives, parses tag arguments, speaks a tag's label
where the tag stands in for the words (InlineLabels), and cleans text for speech.

Calls: re only.
Needs: nothing from other Clack files (the tag grammar is in prompt/system_prompt.md).
Used by: turn.py (streaming parse of every reply), vision/ground.py
    (parse_all / parse_tag on short outputs).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TAG_NAMES = (
    "POINT", "CIRCLE", "ARROW", "HIGHLIGHT", "UNDERLINE", "CARD", "SCENE3D", "FOCUS3D", "DIAGRAM", "MAP", "FOCUS",
    "REMEMBER", "FORGET", "SEEN", "OPEN", "LOOKUP", "CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG", "SCROLL", "ENTER", "KEY", "MENU",
    "FIND", "WAIT", "KEYS", "LOOK", "NOTE", "WORDS", "DONE", "ASK", "FAIL",
    "TYPE",  # [TYPE:text], the act loop's typing step; [TYPE]...[/TYPE] stays a draft block
)
VISUAL_TAGS = {"POINT", "CIRCLE", "ARROW", "HIGHLIGHT", "UNDERLINE"}
MAX_BRACKET = 1400  # a [DIAGRAM] with 8 boxes is about 400 characters, a [MAP] with 16 steps about 900

# ":" separates the name from the arguments; ";" and "|" are accepted too, because the model sometimes
# writes [DIAGRAM; A -> B], and a tag it fails to recognise would be read out loud.
_TAG_RE = re.compile(r"^\[\s*(" + "|".join(TAG_NAMES) + r")\s*[:;|]([^\]\n]*)\]$", re.IGNORECASE)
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
        return r == "" or r[0] in ":;|"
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


# ------------------------------------------------ labels standing in for words
LABEL_TAGS = {"POINT", "CIRCLE", "ARROW", "FOCUS"}  # tags whose label can be spoken (InlineLabels)

_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")
_ARTICLES = ("the", "a", "an")
# After one of these the sentence still needs its noun, so a tag right after it stands in for the words.
_SLOT_WORDS = frozenset("""
the a an your my our their its his her each every another whose
to into onto from of with at through toward towards between via like than called named labeled labelled
click press tap hit select choose open drag toggle enable disable pick use check notice watch follow find
""".split())
# These can also end a phrase ("later on", "and so on", "turn around"), so they count as a slot only
# when the word before them does not make them an adverb.
_PREP_WORDS = frozenset("""
on in over around behind before after about inside outside near above below under beneath within past
along beside for by across against
""".split())
_ADVERB_BEFORE = frozenset("""
later early so then go goes going went carry carries carried turn turns turned switch switches switched log
logs zoom zooms fill sign check checks kick kicks kicked all left soon right shortly long as look looks
looking move moves moving come comes coming keep keeps hold time again even way straight
""".split())
# After one of these the tag fills a gap only at the end of the sentence ("the key part is [POINT:..:the slope].").
_WEAK_SLOT_WORDS = frozenset("is are was were be see and or as".split())
_LABEL_STOP = frozenset("the a an of to in on and or your my our its".split())


def _words(s: str) -> list[str]:
    """Lower-case words of s. Calls: nothing. Needs: nothing."""
    return [w.lower() for w in _WORD_RE.findall(s)]


def _same_word(a: str, b: str) -> bool:
    """The same word, ignoring a plural s. Calls: nothing. Needs: nothing."""
    return a == b or a.rstrip("s") == b.rstrip("s")


class InlineLabels:
    """Speaks a tag's label where the model wrote the tag in place of the words.

    The prompt asks for a tag right before the words about the thing ("notice [POINT:x,y:linear
    line] the linear line going up"), but the model often writes the tag as the words themselves
    ("notice the [POINT:x,y:linear line] going up"). Tags are never spoken, so the thing it was
    pointing at went missing from the speech ("notice the going up"). After each labelled tag
    this looks at the words around it; when the tag fills a gap in the sentence, the label is
    spoken there. It holds back the first word after the tag until it can tell whether the
    model goes on to say the label itself.

    Feed it every piece of reply text (text), each labelled tag with the text spoken just before
    it (tag), and call flush at the end of the reply or before anything else is said.
    Calls: nothing. Needs: nothing from other files.
    Used by: turn.py (_generate).
    """

    def __init__(self) -> None:
        """Nothing waiting. Calls: nothing. Needs: nothing."""
        self.label = ""
        self.mode: str | None = None  # "slot", "weak" or "start" while a label waits for its decision
        self.after = ""               # text after the tag, held until then

    def tag(self, label: str, before: str) -> str:
        """A labelled tag arrived; whether its label is spoken is decided by the text that follows.
        Returns text to speak now: a label still waiting from an earlier tag, decided at once.
        Calls: flush, _mode. Needs: the text spoken just before the tag in this sentence.
        """
        out = self.flush()
        mode = self._mode(before + out, label)
        if mode is not None:
            self.label, self.mode, self.after = label.strip(), mode, ""
        return out

    def text(self, s: str) -> str:
        """Reply text: returns what to speak now (the label first if it fills a gap); "" while deciding.
        Calls: _decide, _release. Needs: nothing.
        """
        if self.mode is None:
            return s
        self.after += s
        d = self._decide(final=False)
        return "" if d is None else self._release(d)

    def flush(self) -> str:
        """End of the reply (or another tag or a draft block): decide now and return what to speak.
        Calls: _decide, _release. Needs: nothing.
        """
        return "" if self.mode is None else self._release(bool(self._decide(final=True)))

    def _release(self, speak: bool) -> str:
        """Hand back the held text, with the label in front if it fills the gap. Calls: nothing."""
        after, label = self.after, self.label
        self.label, self.mode, self.after = "", None, ""
        if not speak:
            return after
        return " " + label + (" " if after[:1].isalnum() else "") + after

    @staticmethod
    def _mode(before: str, label: str) -> str | None:
        """Where the tag sits: "start" (a new sentence), "slot" (after a word that still needs its
        noun), "weak" (after is/see/and/or), or None (after words that read fine without it, such as
        the label itself or "later on"). Calls: _words, _same_word. Needs: nothing.
        """
        lw = [w for w in _words(label) if w not in _LABEL_STOP]
        if not lw or re.search(r"\d\s*[,:]", label) or not re.search(r"[A-Za-z]", label):
            return None  # nothing to say, or not words ("428,609:Expansion valve" from a malformed tag)
        b = before.rstrip()
        if not b or b[-1] in ".!?:":
            return "start"
        if not b[-1].isalnum():
            return None
        ws = _words(b[-120:])
        if any(_same_word(w, x) for w in ws[-3:] for x in lw):
            return None  # it has just said the label: "the compressor [POINT:...:Compressor]"
        last = ws[-1] if ws else ""
        if last in _SLOT_WORDS:
            return "slot"
        if last in _PREP_WORDS:
            return None if len(ws) > 1 and ws[-2] in _ADVERB_BEFORE else "slot"
        return "weak" if last in _WEAK_SLOT_WORDS else None

    def _decide(self, final: bool) -> bool | None:
        """Speak the label? True or False, or None while the text after the tag is too short to tell.
        Calls: _words, _same_word. Needs: nothing.
        """
        s = self.after.lstrip()
        if not s:
            return self.mode == "slot" if final else None
        first = s[0]
        if self.mode == "start" and first.isupper():
            return False  # a new sentence about it starts: "[POINT:...] This is where..."
        if not first.isalnum():
            # punctuation straight after the tag: the tag was the words ("goes to the [POINT:...], where")
            if self.mode == "weak":
                return first in ".!?"  # "the key part is [POINT:...]." but not "as you can see [POINT:...], it"
            return self.mode == "slot" or first == ","
        if self.mode == "weak":
            return False  # "this is [POINT:...] where it gets hot" reads fine without it
        ws = _words(s)
        if not final and s[-1].isalnum():
            ws = ws[:-1]  # the last word may still be growing
        while ws and ws[0] in _ARTICLES:
            ws = ws[1:]
        if not ws:
            return (self.mode == "slot") if final else None
        lw = [w for w in _words(self.label) if w not in _LABEL_STOP]
        return not any(_same_word(ws[0], x) for x in lw)  # unless it goes on to say it: "the [POINT:...] linear line"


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
        box = _split_numbers(args, 4)  # the model sometimes gives a box: point at its centre
        if box is not None:
            (x1, y1, x2, y2), label = box
            out.numbers, out.label = [(x1 + x2) / 2, (y1 + y2) / 2], label
            return out
        r = _split_numbers(args, 2)
        if r is None:
            log.info("tag_malformed [%s]", tag.name)
            return None
        out.numbers, out.label = r
        return out
    if name in ("CIRCLE", "HIGHLIGHT", "UNDERLINE"):
        r = _split_numbers(args, 4)
        if r is None:
            log.info("tag_malformed [%s]", tag.name)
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
    if name == "FOCUS":
        out.label = out.text  # the box name: spoken if the tag stands in for it (InlineLabels)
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
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)  # also the space a removed tag leaves: "the compressor ."
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()
