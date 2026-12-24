"""Everyday commands macOS can do itself: "remind me to call mom at 5", "rename this to March invoice", "volume to 40".

    the words -> parse(): an Op with typed fields, in code, no model
    words that clearly name such a command but do not come apart -> fill(): the 9B copies the fields out of the words, code checks them
    Op -> guard.direct_risk -> the shell does it, reads it back and shows it (Control/DirectActions.swift) -> say(): what was read back

The act prompt never hears of any of this: code chooses the direct way. What macOS has no public way for (Bluetooth, brightness), and
anything about what is on a page, is not an Op and goes to the act loop. A command with a second part ("... and then ...") is not
one either: the act loop does the whole of it.

A result that does not show the asked state is a failure, whatever the call returned (verified). Two files that match are a question.

Calls: when (times), intent.clean, protocol (DirectRequest), guard. Needs: the shell's Control/DirectActions.swift.
Used by: turn.py (_direct), bench/direct_eval.py, tests.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import guard, when
from . import protocol as P
from .intent import BROWSERS, clean, is_order

log = logging.getLogger(__name__)

FOLDERS = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures", "music": "Music", "movies": "Movies", "home folder": "Home", "photos folder": "Pictures"}
KINDS = {"pdf": "pdf", "pdfs": "pdf", "screenshot": "screenshot", "screen shot": "screenshot", "photo": "image", "picture": "image", "image": "image", "video": "movie", "movie": "movie", "spreadsheet": "spreadsheet",
         "presentation": "presentation", "slides": "presentation", "word document": "document", "document": "document", "doc": "document", "zip": "archive", "folder": "folder"}


@dataclass
class Op:
    """One direct action: its name ("reminder.add") and typed fields. Calls: nothing."""

    op: str
    args: dict[str, Any] = field(default_factory=dict)

    def same(self, want: dict) -> bool:
        """For the benches: is this what was meant? A list in `want` means any of these. Calls: nothing."""
        def norm(v):
            return " ".join(re.findall(r"[\w.'@+-]+", str(v).lower())) if isinstance(v, str) else v

        w = {k: v for k, v in want.items() if k != "op"}
        mine = {k: v for k, v in self.args.items() if v not in ("", None)}
        w = {k: v for k, v in w.items() if v not in ("", None)}
        return self.op == want.get("op") and set(mine) == set(w) and all(
            any(norm(mine[k]) == norm(x) for x in (v if isinstance(v, list) else [v])) for k, v in w.items())


# ------------------------------------------------------------------ what is not a direct action
_MORE = re.compile(r"(?:,| and| then) (?:then )?(?:(?:open|play|click|send|write|tell|find|search|go to|put|add|make|set|turn|show|read|remind|move|rename|copy|delete|fill|close|mute|take|start)\b|see (?:if|what))", re.IGNORECASE)
_ON_PAGE = re.compile(r"\b(?:on|in|from) (?:this|the|that) (?:page|site|website|table|list|board|document|spreadsheet|slide|video|video player|app|game|form|chat|thread|email|image|picture)\b"
                      r"|\b(?:layer|paragraph|row|column|cell|slide|slider|button|link|heading|title|bold|italic|pop-?up|banner|tooltip|comment|email|message|result|video|song \d)s?\b", re.IGNORECASE)
_ASKS = re.compile(r"^(?:how|what|what's|why|where's|when|which|who|is|are|does|did|explain|show me how|tell me)\b", re.IGNORECASE)


# ------------------------------------------------------------------ the wrapping around an order
# People do not say commands: "Hey, would you mind turning the Wi-Fi back on when you get a chance". 387 paraphrases by the 9B
# (bench/phrases_eval.py) named the same things as the rules here, and 60% were not understood, for the words around them.
_YOU = r"(?:you|we|someone|somebody|anybody|anyone)"
_BEFORE = re.compile("^(?:" + "|".join((
    r"(?:excuse me|pardon me|y'know|you know|wait a (?:second|sec|minute|moment)|one (?:second|sec|moment))\b", r"(?:could|can|may|might) i ask you to\b", r"handle(?= \w+ing\b)", r"(?:here's |this is )?my request (?:is )?to\b", r"perform the action\b", r"d'ya mind\b",
    r"(?:sorry to bother you|(?:tell|ask) (?:my|the) (?:mac|computer|machine)(?: to)?)\b", r"(?:hey|hi|hello|yo|okay|ok)[\s,]+(?!open|close|turn|set|make|take|add|put|mark\b(?!,))[a-z]+,", r"(?:um+|uh+|uhm|er|ah|oh|hm+|mhm|hey|hi|hello|yo|okay|ok|alright|all right|so|well|now|sorry|whoa|whoops|oops|sheesh|listen|look|actually|honestly|absolutely|like|just|please"
    r"|kindly|maybe|possibly|perhaps|quickly|also|then|and|but|siri|buddy|man|friend|dude|sir|there|here|guys|quick one|real quick|alrighty|sure|literally|wait|hold on|assistant|helper|computer|what's up)\b(?! (?:mode|is|are)\b)", r"[a-z]+,(?= (?:please|can|could|would|will|i|just|listen)\b)",
    rf"{_YOU}(?: else)?(?: please| just)?\b(?= \w+ (?:the|this|my|that|a|an|it|[\w-]+\.\w+)\b)", rf"why don't {_YOU}\b|you (?:better|should|need to|have to)\b|{_YOU} should\b|d'you mind\b",
    r"(?:(?:if|when(?:ever)?) (?:you|it's) (?:can|could|get a chance|have a (?:moment|minute|second)|don't mind|possible))\b",
    rf"(?:can|could|would|will|won't|wanna|do) {_YOU}(?: else)?(?: (?:please|maybe|possibly|just|kindly|perhaps|also|want to|have (?:a|one) (?:moment|second|minute) to))*\b(?! (?:mind|know|think|see|have|remember|explain|tell)\b)",
    rf"(?:would|do|does)(?: {_YOU})? mind(?: if (?:i|we|{_YOU}))?\b|mind(?: if (?:i|we))?\b", r"(?:is|would) it (?:be )?possible(?: for you)? to\b",
    rf"i(?:'d| would)(?: really)? (?:like|love|appreciate)(?: it)?(?: if)?(?: {_YOU}(?: (?:could|would|can))?)?(?: to)?\b", rf"i (?:was )?(?:hoping|wondering|wonder|hope)(?: if| that)? {_YOU} (?:could|would|can|might)\b",
    r"i(?:'m| am) (?:trying|going|about|looking) to\b", rf"i(?: really| just)? (?:need|want)(?: {_YOU})?(?: help)?(?: to)?\b(?! remember\b| be reminded\b)", r"(?:can|could|may|might) i (?:please )?(?:have|get)\b",
    r"(?:help|assist)(?: me)?(?: out)?(?: to| with| in| by)?\b", r"(?:go (?:ahead|on)|hurry up|come on)(?: and)?\b", r"(?:make|be) sure(?: to)?\b", r"(?:feel free|remember|try|get ready) to\b(?! remind\b)",
    r"(?:do me|do) a (?:quick )?favou?r(?: and)?\b", r"do something and\b", r"do a thing where it\b", r"(?:take|have) a (?:shot|go|stab) at\b", r"take care of(?= \w+ing\b)",
    r"(?:just )?(?:give|execute|run|issue) (?:the|a)(?: \w+)? command to\b", r"let(?:'s| us)\b", r"who can\b(?=.*\bfor me\b)")) + r")[\s,.!:]*", re.IGNORECASE)
_AFTER = re.compile(r"[\s,.!?]+(?:" + "|".join((
    r"for now", r"please and thank you|and thank you", r"please", r"for (?:me|us)", r"thanks|thank you|thx|cheers", r"okay|ok|alright", r"real quick|quickly", r"(?:right |just )?(?:now|away|this (?:second|minute|instant))", r"(?:over |right |around )?here|(?:right |over )?there", r"already|actually|then|too|as well",
    r"(?:would|will|could|can|won't) (?:you|ya)(?: please)?", r"when(?:ever)? you(?:'re| are)? (?:can|free|ready|get (?:a|the) (?:chance|moment|second|minute)|have (?:time|a (?:chance|moment|minute|second)))",
    r"when(?:ever)? you (?:get|have|find) a (?:sec|chance|moment|minute|second)|if you (?:get a chance|please|have a (?:sec|minute|moment))|sometime(?: soon)?|i guess|like now|so i can leave(?: this place)?|or something",
    r"if (?:you (?:can|could|don't mind|would|want|please|wouldn't mind)|possible|that's (?:ok|okay|alright|possible))", r"(?:would|will) be (?:great|nice|awesome|perfect|good|lovely)", r"(?:is )?what i need", r"as soon as (?:you can|possible)|at your convenience",
    r"babe|buddy|dude|siri|(?<=, )(?:man|friend|sir|mate)", r"topic")) + r")$", re.IGNORECASE)
_ING = {"putting": "put", "setting": "set", "getting": "get", "cutting": "cut", "shutting": "shut", "dropping": "drop", "stopping": "stop", "skipping": "skip", "quitting": "quit", "taking": "take", "making": "make", "closing": "close", "moving": "move", "renaming": "rename",
        "creating": "create", "placing": "place", "muting": "mute", "pausing": "pause", "raising": "raise", "increasing": "increase", "decreasing": "decrease", "reducing": "reduce", "deleting": "delete", "removing": "remove", "scheduling": "schedule", "writing": "write", "composing": "compose",
        "enabling": "enable", "disabling": "disable", "changing": "change", "completing": "complete", "resuming": "resume", "duplicating": "duplicate", "rescheduling": "reschedule", "giving": "give", "jotting": "jot", "popping": "pop"}


_POLITE_END = re.compile(r"[\s,.!?]+(?:please|for (?:me|us)|thanks|thank you|(?:would|will|could|can) you(?: please)?|when(?:ever)? you (?:can|get (?:a|the) chance|have (?:time|a (?:moment|minute|second)))|if you (?:can|could|don't mind))$", re.IGNORECASE)


def bare(said: str, end: re.Pattern = _AFTER) -> str:
    """An order without its wrapping: "I was hoping you could pause the music please" -> "pause the music". end: what may go at the end;
    only politeness (_POLITE_END) where the words are kept: "the keys are over here" is not "the keys are". Calls: re."""
    s = said.strip(" ,.!?")
    for _ in range(12):
        t = _BEFORE.sub("", re.sub(r"\blike (?=(?:an?|the) )", "", s, flags=re.IGNORECASE), count=1).strip(" ,.!?")
        w = t.split(" ", 1)
        low = w[0].lower()
        if t != s and low.endswith("ing") and len(low) > 5:  # after "would you mind", "help me with"
            t = " ".join([_ING.get(low, low[:-3]), *w[1:]])
        t = end.sub("", t).strip(" ,.!?") or t
        if t == s:
            break
        s = t or s
    return s


_SHORTER = [(re.compile(a, re.IGNORECASE), b) for a, b in (
    (r"^(?:take|get(?! rid)|grab|pick) (.+?) and (move|put|set|copy|place|transfer|drag|open|delete|rename|throw|drop|toss) (?:it|that)\b", r"\2 \1"),
    (r"^drop (?=.+ (?:in|into|to) the (?:trash|bin)$)", "move "), (r"^(?:take |get |grab |snap |capture )?a (?:quick )?(screen ?shot)(?: taken)?(?= of|$)", r"take a \1"), (r"^(?:terminate|get out of|close out of) (?=[A-Z])", "quit "), (r"^exit this (?=[A-Z])", "quit "),  # "take X and move it to Y"
    (r"\b(delete|trash|remove) (.+?) and (?:put|move|throw) it (?:in|into|to) the (?:trash|bin)$", r"\1 \2"), (r"^(.+?) and (?:place|put|save) it (on|in|to|into) ", r"\1 \2 "),
    (r"\b(?:(?:over|right|back(?! to (?:the|my) last)|straight|directly) )+(?=(?:to|into|onto|in|on)\b)", ""), (r"\b(?:the|that|this) (?:file|document|pdf) (?:called |named )?(?=[\w -]+\.\w{2,5}\b)", ""), (r"(\.\w{2,5}) (?:file|document)\b", r"\1"),
    (r"(?<=\w) on (?:my|the|this) (?:mac|computer|laptop|machine|device)(?= to\b|$)", ""), (r"\bthe my\b", "my"), (r"\blist of reminders\b", "reminders"), (r"^(?:reposition|transfer|relocate|shift|update) ", "move "), (r"^set ((?:my |the )?reminder (?:about|to|for) .+?) (?:for|to) ", r"move \1 to "),
    (r"^(?:pop|crack|pull) open |^open up |^launch (?=[\w -]+\.\w{2,5}$)", "open "), (r"(\.\w{2,5}) (?:right |straight |all the way )?(?:up|down|over|out)\b", r"\1"), (r"\b(?:filename|file name|name) (?:for|of) (?=[\w -]+\.\w{2,5}\b)", ""),
    (r"^(rename .+? (?:to|into|as)) (?:be |become )?(?:(?:a )?(?:new )?name )?(?:called |named )?", r"\1 "), (r"^(quit|exit|close|kill) (?:the |this )?(?:app|application|program) (?=\w)", r"\1 "), (r"\b(?:right here|located|to be made) (?=(?:in|on)\b)", ""), (r"^(?:the |my )?volume (?:is |should be |be )?(?:set )?(?:to|at) ", "set the volume to "), (r"^an? (e-?mail|message) (?:drafted |written )?(?=(?:to|for) )", r"draft an \1 "), (r"^get (.+?) open$", r"open \1"), (r"^fire up ", "turn on "), (r"^whip (.+?) to ", r"set \1 to "), (r"\b(quit|close|kill|exit|stop) (?:the )?([\w .]+?) (?:program|app|application|process)(?: on (?:the|my) (?:computer|mac))?$", r"\1 \2"),
    (r"\b(?:left|right|top|bottom) (?:half )?of (?:my|the) (?:mac )?(?:display|screen|monitor)$", lambda m: m.group(0).split()[0]),
    (r"\b(?:audio|sound) volume\b", "volume"), (r"\b(?:raise|increase|bump|pick|boost) (the |my |that )?volume(?: level)? up\b", r"turn \1volume up"), (r"^(?:switch|move|skip) (?:it )?(?:on )?to the next (?=song|track)", "next "), (r"\b(?:the )?(?:destination )?(?:folder )?(?:called )?my (documents|downloads|pictures|music|movies)(?: folder| directory)?\b", r"my \1 folder"), (r"\b(desktop) (?:folder|directory)\b", r"\1"),
    (r"\b(?:and|then|which|that)?[ ,]*(?:please )?(?:name|call|label|title)(?:s|d|ed)? it |\bthat we(?:'ll| will) call |\b(?:with|by|under) the name(?: of)? |\b(?:labell?ed|titled) ", " called "), (r"\b(?:brand[- ]new|fresh new|fresh)\b", "new"),
    (r"^(?:whip up|get(?: me)?|pop|put together|make up|type out|set up|spin up)(?= (?:an? )?(?:new )?(?:folder|e-?mail|draft|mail|note|timer)\b)", "make"),
    (r"^(?:i need |i want )?(.+?) (?:needs? to be |has to be |should be |to be )?(minimi[sz]e|rename|unmute|mute|close|move|delete|open|copy)d\b", r"\2 \1"), (r"\s+(?:immediately|at once|asap|right away|before we wrap up)$", ""), (r"  +", " "))]


def shorter(said: str) -> str:
    """The same command the short way: "take a.pdf and move it over to the my documents folder" -> "move a.pdf to my documents folder".
    Only for commands about files, windows and the like; what is written down stays as it was said. Calls: re."""
    s = said
    for rx, to in _SHORTER:
        s = rx.sub(to, s).strip(" ,")
    return s


# A title that begins like this, or still has a time in it, was not taken apart: "me in 30 minutes to move the laundry".
_LEFTOVER = re.compile(r"\b(?:to|for|on|at|in|about|onto|the|a|an|and|which|so|with|from|of)$|@|^(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tomorrow|tonight) (?:to|about|that)\b|^(?:me|us|for|in|on|at|by|about|that|to|now|later|just|regarding|around|this|next|when)\b|\b(?:at|by|on|in|until|before|after) (?:\d|noon|midnight|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|an? (?:hour|minute)|mon|tues|wednes|thurs|fri|satur|sun)"
                       r"|\b(?:a\.?m|p\.?m|o'clock|minutes?|hours?|tomorrow|tonight|remind(?:er|ed)?s?|calendar|notification)\b", re.IGNORECASE)


# A name with one of these around it was not taken apart either: "report.docx up", "budget.xlsx when you get a sec", "be called ideas", "app Slack".
_LOOSE = re.compile(r"\bwhich\b|\b(?:on|onto|in|into) (?:the|my) (?:desktop|documents|downloads|pictures|trash|bin)\b|^(?:have|up|down|over|out|be|be called|this|that|app|program|application|filename|(?:text )?file|to|into|as|from)\b.|.\b(?:up|down|over|out|right|known|located|sometime|soon|when|if|while|because|so|instead)$"
                    r"|\b(?:when(?:ever)?|if|while|so) (?:you|i|we|it|that)\b|\b(?:called|named|known as)\b", re.IGNORECASE)
_COMMAND = re.compile(r"^(?:set|put|add|schedule|create|make|write|copy|jot|send|remind|move|mark|take|give)\b", re.IGNORECASE)
_POSTS = re.compile(r"^(?:posts?|tweets?|messages?|e-?mails?|sends?|uploads?|deliver\w*|pick-?ups?|notes?|alerts?|alarms?|timers?|folders?|files?|documents?|it|this|that)\b", re.IGNORECASE)  # "schedule a post": something else's schedule


def sure(op: Op, by_model: bool = False) -> bool:
    """Did the words come apart cleanly? Else the model is asked to copy the fields (fill). by_model: it did, and may have copied the command
    with them ("put the ingredients in a new note"). Calls: nothing."""
    text = str(op.args.get("title") or op.args.get("text") or "")
    if op.op == "note.add":
        return not re.search(r"\bin an e-?mail to\b", text, re.IGNORECASE) and (not by_model or not re.search(r"\bnotes?\b", text, re.IGNORECASE))
    if op.op.startswith("file.") or op.op == "app":  # a file name ends where its ending is
        names = [str(op.args.get(k) or "") for k in ("what", "name", "to")]
        return not any(_LOOSE.search(n) or (e := _EXT.search(n)) is not None and e.end() < len(n) for n in names if n not in ("this", "latest"))
    if op.op.split(".")[0] not in ("reminder", "event"):
        return True
    if op.op.startswith("event") and re.search(r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow)\b|^(?:notes?|reminders?|alerts?|alarms?|notifications?)\b|\b(?:reminder|alert|alarm|notification|prompt|note)$", text, re.IGNORECASE):
        return False  # "our Friday dinner with Lena for 7 pm" was put on today; a "passport alert" is no event
    return not (_LEFTOVER.search(text) or op.op == "event.add" and _POSTS.match(re.sub(r"^(?:an? |the )", "", text)) or by_model and _COMMAND.match(text) and op.op == "event.add")


def _t(s: str) -> str:
    """A title or name as it was said, without the words around it. Calls: re."""
    s = re.sub(r"^(?:that|to|about|for|called|named|titled|saying|says|of|:)\s+", "", s.strip(" ,.:;!?\"“”'"), flags=re.IGNORECASE)
    return re.sub(r"\s+(?:please|for me|thanks|thank you|now|okay|ok)$", "", s, flags=re.IGNORECASE).strip(" ,.:;!?\"“”")


def _my(s: str) -> str:
    """"my mom" stays; "the milk one" loses its article. Calls: re."""
    return re.sub(r"\s+(?:one|reminder|event|appointment|meeting)$", "", re.sub(r"^(?:the|my|our)\s+", "", _t(s), flags=re.IGNORECASE), flags=re.IGNORECASE) or _t(s)


def parse(text: str, now: datetime | None = None, front: str = "") -> Op | None:
    """The direct action some words ask for, None when they ask for none, or not clearly. front: the app in front (a "tab" is a
    browser's, "this" is what is selected in the Finder). Calls: every _family below, in an order where the more special one comes first."""
    now = now or datetime.now()
    said = clean(re.sub(r"\s+", " ", (text or "").replace("’", "'"))).strip(" ,.!?")
    said = re.sub(r"[\s,]+(?:please and thank you|please|for me|thanks|thank you|okay|ok|real quick|right now)$", "", said, flags=re.IGNORECASE)
    if not said or len(said.split()) > 40:
        return None
    said = re.sub(r"\b(reminder|notification|timer|alarm|note|event|appointment|folder|tab|draft) for (?:me|us)\b", r"\1", said, flags=re.IGNORECASE)
    said = re.sub(r"\b(?:set|send me|give me|put|do|jot down|write down|create|make|add) (?:an?|the)(?: quick)? (?:notification|alert|reminder)\b(?: down)?", "set a reminder", said, count=1, flags=re.IGNORECASE)
    core = bare(said)
    short = shorter(core)
    whole = bare(said, _POLITE_END)
    for families, ways in ((_WRITES, (said, whole, core, short)), (_DOES, (short, core, said))):  # as it was said first where the words are kept
        for words in dict.fromkeys(ways):
            for family in families:
                if family is _note and words not in (said, whole):
                    continue
                op = family(words, now, front)
                if op is not None and sure(op):
                    return op
    return None


# ------------------------------------------------------------------ the families
def _undo(s: str, now: datetime, front: str) -> Op | None:
    """"undo that", "put it back". Calls: nothing."""
    if re.match(r"^(?:undo(?: (?:that|this|it|the last (?:thing|one)|what you (?:just )?did))?|put (?:it|that|them) back(?: (?:how|where|the way) (?:it|they) (?:was|were))?|change (?:it|that) back|take that back|reverse that|revert that)$", s, re.IGNORECASE):
        return Op("undo")
    return None


def _timer(s: str, now: datetime, front: str) -> Op | None:
    """"set a timer for 5 minutes", "10 minute timer", "cancel the timer". Calls: when.seconds."""
    if re.search(r"\bremind me\b", s, re.IGNORECASE):  # "a timer to remind me in 20 minutes to check the laundry": of what would be lost
        return None
    if re.match(r"^(?:stop|cancel|kill|end|turn off|clear|delete)(?: (?:the|my|that|all|this))? (?:[\w-]+ )?(?:timers?|alarm)$", s, re.IGNORECASE):
        label = re.match(r"^\w+(?: off)?(?: (?:the|my|that|all|this))? ([\w-]+) timer$", s, re.IGNORECASE)
        return Op("timer", {"cancel": True, **({"label": label.group(1).lower()} if label and label.group(1).lower() not in ("the", "my", "that", "all", "this") else {})})
    wake = re.match(r"^(?:wake me(?: up)?|ping me|buzz me|let me know|tell me|alert me|give me a shout) in (?P<len>.+)$", s, re.IGNORECASE)
    if wake:
        n = when.seconds(wake.group("len"))
        return Op("timer", {"seconds": int(n)}) if n and re.fullmatch(when._LENGTH, when.digits(wake.group("len").lower())) else None
    if not re.search(r"\btimer\b", s, re.IGNORECASE) or _ASKS.match(s) and not re.match(r"^(?:how|what) about\b", s, re.IGNORECASE) or re.search(r"\btimer (?:on|in) (?:the|this)\b", s, re.IGNORECASE):
        return None
    n = when.seconds(re.sub(r"(\d+|\w+)[ -](minute|second|hour)\b", r"\1 \2", s))
    if not n:
        return None
    label = re.search(r"\b(?:an?|the|my) ([a-z]+) timer\b", s, re.IGNORECASE)
    named = re.search(r"\btimer (?:called|named) ([\w ]+?)(?= for\b|$)", s, re.IGNORECASE) or re.search(r"\bfor (?:the |my )?([a-z]+)$", s, re.IGNORECASE)
    word = (label or named).group(1).lower() if label or named else ""
    if re.fullmatch(r"(?:minutes?|seconds?|hours?|new|quick|short|\w*teen|\w*ty|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|me)", word):
        word = ""
    return Op("timer", {"seconds": int(n), **({"label": word} if word else {})})


_REM_ADD = re.compile(r"^(?:remind me|(?:please )?(?:set|create|make|add|give me|put in|new)(?: me)?(?: up)?(?: an?| another)?(?: new)? reminder|i need to remember|i have to remember|i need to be reminded|don't let me forget|make sure i don't forget|help me remember|reminder)\b[\s,:]*(?P<rest>.*)$", re.IGNORECASE)
_REM_IS = re.compile(r"^(?:an? )?(?:quick )?reminder(?: to)?[:,]? (?=\w)", re.IGNORECASE)  # "just a reminder: call Aunt May"
_REM_LIST = re.compile(r"^(?:add|put|stick|throw|pop|write) (?P<what>.+?) (?:to|on|onto|in|into) (?:my |the )?(?:reminders?|to[- ]?dos?)(?: list| app)?\b[\s,]*(?P<when>.*)$", re.IGNORECASE)
_REM_DONE = re.compile(r"^(?:(?:mark|tick|check|cross)(?: off)? (?P<a>.+?)(?: as)?(?: (?:done|complete|completed|finished|off))?(?: (?:in|on|from|off) (?:my )?(?:reminders?|to-?dos?|list|to-?do list|reminders list))?|(?:complete|finish) (?:the |my )?(?P<b>.+?) reminder|i(?:'ve| have)? (?:already )?(?:did|done|finished|completed) (?P<c>.+?),? (?:so )?(?:check|tick|cross|mark) (?:it|that) (?:off|as done|done))$", re.IGNORECASE)
_REM_MOVE = re.compile(r"^(?:move|push|change|reschedule|postpone|snooze|delay|shift|bump) (?:back )?(?:the |my |that )?(?:(?:reminder|alert|notification) (?:about|to|for) (?P<a>.+?)|(?P<b>.+?) (?:reminder|alert|notification))(?: over)? (?:to|onto|until|till|for|by) (?P<when>.+)$", re.IGNORECASE)


def _reminder(s: str, now: datetime, front: str) -> Op | None:
    """Adding, finishing and moving reminders. Calls: when.take / read."""
    m = _REM_MOVE.match(s)
    if m:
        w, rest = when.take(m.group("when"), now)
        return Op("reminder.move", {"title": _t(m.group("a") or m.group("b")), "due": w.iso}) if w and not rest else None
    m = _REM_DONE.match(s)
    if m and (m.group("c") or m.group("b") or re.search(r"\b(?:done|complete|completed|finished|off|reminders?|to-?dos?|to-?do list)\b", s, re.IGNORECASE)) and not _ON_PAGE.search(s):
        title = _t(m.group("a") or m.group("b") or m.group("c"))
        title = re.sub(r"^(?:off\s+)?(?:(?:the |my |that )?reminder (?:(?:to|about|for|called) )?)?(?=\w)", "", title, flags=re.IGNORECASE)
        return None if re.fullmatch(r"(?:it|that|this|them|everything|all(?: of (?:them|it))?|both.*|.* and .*)", title, re.IGNORECASE) else Op("reminder.done", {"title": title})
    m = _REM_LIST.match(s)
    if m:
        w, rest = when.take(m.group("when"), now) if m.group("when") else (None, "")
        if rest and w is None:
            return None
        what, w = (m.group("what"), w) if w else (lambda r: (r[1], r[0]))(when.take(m.group("what"), now))
        return Op("reminder.add", {"title": _t(what), "due": w.iso if w else ""})
    s = _REM_IS.sub("remind me to ", s)
    late = re.match(r"^(?:i (?:need|have|want) to )?(?:remember to )?(?P<what>.+?),? (?:so |and |please )?(?:can you |could you )?remind me(?: about (?:it|that))?(?: again)?\s*(?P<when>.*)$", s, re.IGNORECASE)
    if late and not re.match(r"^remind me", s, re.IGNORECASE) and late.group("when"):
        w, rest = when.take(late.group("when"), now)
        what = re.sub(r"^(?:i (?:need|have|want) to |remember to )+", "", late.group("what"), flags=re.IGNORECASE)
        return Op("reminder.add", {"title": _t(what), "due": w.iso}) if w and not rest and not _ASKS.match(what) else None
    m = _REM_ADD.match(s)
    if not m or not m.group("rest"):
        return None
    rest = m.group("rest")
    if re.match(r"^(?:what|how|why|who|where|when|which|if|of (?:what|how|who))\b", rest, re.IGNORECASE):  # "remind me what a mutex is": a question
        return None
    w, what = when.take(re.sub(r"^(?:for|on)\s+(?=\S)", "", rest, flags=re.IGNORECASE) if when.take(re.sub(r"^(?:for|on)\s+", "", rest, flags=re.IGNORECASE), now)[0] else rest, now)
    title = _t(what)
    return Op("reminder.add", {"title": title, "due": w.iso if w else ""}) if title and not _MORE.search(title) else None


_CAL = r"(?:my |the |our )?(?:calendar|schedule|agenda|diary)"
_EV_PUT = re.compile(rf"^(?:put|add|stick|throw|enter|write|pop|place|drop) (?P<what>.+?) (?:to|on|onto|in|into) {_CAL}\b[\s,]*(?P<when>.*)$", re.IGNORECASE)
_EV_MAKE = re.compile(r"^(?:schedule|book in|set up|pencil in|plan) (?P<what>.+)$|^(?:create|make|add|new)(?: me)?(?: an?)?(?: new)? (?:calendar )?(?:event|appointment|calendar entry)\b[\s,:]*(?P<made>.*)$", re.IGNORECASE)
_EV_BLOCK = re.compile(r"^block (?:off |out )?(?P<when>.+?) for (?P<what>.+)$", re.IGNORECASE)
_EV_HAVE = re.compile(rf"^i(?:'ve| have)(?: got)? (?P<what>.+?),? (?:so |and |please |can you )?(?:put|add|stick) (?:it|that) (?:to|on|onto|in|into) {_CAL}$", re.IGNORECASE)
_EV_MOVE = re.compile(r"^(?:move|push|change|reschedule|postpone|shift|bump|transfer) (?:back )?(?P<what>(?:the |my |our )?[\w' &-]+?) (?:to|until|till|for) (?P<when>.+)$", re.IGNORECASE)
_LONG = re.compile(r"^(?P<a>an? |the )?(?P<len>(?:\d+(?:\.\d+)?|half an?|an?|one)[ -](?:hour|minute|min)s?(?: long)?)\s+(?P<what>.+)$", re.IGNORECASE)


def _event(s: str, now: datetime, front: str) -> Op | None:
    """Adding and moving calendar events. Only with a day or a time: "schedule a call with the bank" alone is not enough.
    Calls: when.take, when.seconds."""
    what = at = None
    for rx in (_EV_HAVE, _EV_BLOCK, _EV_PUT, _EV_MAKE):
        m = rx.match(s)
        if m:
            g = m.groupdict()
            what, at = g.get("what") or g.get("made"), g.get("when") or ""
            break
    if what is not None:
        w, rest = when.take(at, now) if at else (None, "")
        if w is None or rest:
            w, what = when.take(what if not at else f"{what} {at}", now)
        if w is None or not what:
            return None
        span = None
        m = _LONG.match(when.digits(what))
        if m:
            span, what = when.seconds(m.group("len").replace("-", " ")), m.group("what")
        what = re.sub(rf"\s+(?:to|on|onto|in|into) {_CAL}\b", "", what, flags=re.IGNORECASE)
        title = _t(re.sub(r"^(?:an? |the |my )(?=(?!call|chat)[\w])", "", what, flags=re.IGNORECASE))
        if not title or _MORE.search(title) or _ON_PAGE.search(title) or _POSTS.match(title):
            return None
        if w.timed and w.end is None and 1 <= w.at.hour <= 11 and re.search(r"\b(?:dinner|supper|drinks|evening)\b", title, re.IGNORECASE) and not re.search(r"\ba\.?m\b|morning", s, re.IGNORECASE):
            w = when.When(w.at.replace(hour=w.at.hour + 12))  # dinner at 7
        end = w.end or (w.at.fromtimestamp(w.at.timestamp() + span) if span and w.timed else None)
        return Op("event.add", {"title": title, "start": w.iso, **({"end": end.strftime("%Y-%m-%dT%H:%M")} if end else {})})
    m = _EV_MOVE.match(s)
    if m and not _ON_PAGE.search(s):
        w, rest = when.take(m.group("when"), now)
        if w is not None and not rest:
            title = re.sub(r"^(?:the|my|our)\s+", "", _t(m.group("what")), flags=re.IGNORECASE)
            return Op("event.move", {"title": title, "start": w.iso}) if title.lower() not in ("it", "this", "that", "them") else None
    return None


_NOTE = re.compile(r"^(?:(?:make|create|write|take|add|start|open|leave)(?: me)?(?: an?| another| the)?(?: new| quick)? note|new note|(?:quick )?note(?: to self)?(?=[ ,:])|jot (?:this |that |it )?down|write (?:this|that) down|take (?:this|that) down|note (?:this |that )?down|make a note)\b[\s,:]*(?P<text>.*)$", re.IGNORECASE)


def _note(s: str, now: datetime, front: str) -> Op | None:
    """"make a note that says buy eggs". Calls: nothing."""
    m = _NOTE.match(s)
    if not m:
        return None
    text = m.group("text").strip()
    if re.match(r"^(?:to|for) (?!self\b|myself\b)", text, re.IGNORECASE):  # "a note to my landlord": a letter
        return None
    text = re.sub(r"^(?:in (?:my )?(?:the )?notes(?: app)?\b[\s,:]*)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:that says|which says|saying|that reads|with(?: the text)?|(?:to|for) (?:self|myself)|that|about|called|titled|of|to|:)\s*[,:]?\s*", "", text, flags=re.IGNORECASE).strip(" ,.:")
    if not text or re.match(r"^(?:the|this|these|what|everything|all|down)\b.*\b(?:page|screen|ingredients|results?|here|above|below|on screen)\b", text, re.IGNORECASE) or _MORE.search(text):
        return None  # nothing to write, or something that has to be read off the screen first
    return Op("note.add", {"text": text})


_MAIL = re.compile(r"^(?:draft|start|write|compose|begin|create|make|new|prepare)(?: me)?(?: up)?(?: an?)?(?: new)?(?: draft)? (?:e-?mail|mail|message|note)(?: draft(?:ed)?)?\b[\s,:]*(?:addressed |to send |to be sent )?(?:to |for )(?P<to>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)[\s,:]*(?P<rest>.*)$", re.IGNORECASE)


def _mail(s: str, now: datetime, front: str) -> Op | None:
    """A draft to an address: written, never sent. Calls: re."""
    t = re.sub(r"\b([\w.+-]+) at ([\w-]+) dot (com|org|net|edu|io|co|de|fr|uk|gov|me)\b", r"\1@\2.\3", s, flags=re.IGNORECASE)
    t = re.sub(r"\b([\w.+-]+) at ([\w-]+\.(?:com|org|net|edu|io|co|de|fr|uk|gov|me))\b", r"\1@\2", t, flags=re.IGNORECASE)
    m = _MAIL.match(t)
    if not m:
        return None
    rest, out = re.sub(r"[\s,]*(?:but |and )?(?:don't|do not) send it(?: yet)?$", "", m.group("rest"), flags=re.IGNORECASE), {"to": m.group("to")}
    body = re.search(r"(?:^|[\s,]+(?:and )?)(?:saying|that says|which says|and say|telling (?:him|her|them)|body)\b[\s,:]*(?P<b>.+)$", rest, re.IGNORECASE)
    if body:
        out["body"], rest = _t(body.group("b")), rest[: body.start()]
    subject = re.search(r"(?:^|\b)(?:with (?:the )?subject(?: line)?|subject(?: line)?|about|regarding|concerning|on|re)\b[\s,:]*(?P<s>.+)$", rest.strip(" ,"), re.IGNORECASE)
    if subject:
        out["subject"], rest = _t(subject.group("s")), rest.strip(" ,")[: subject.start()]
    return Op("mail.draft", out) if not rest.strip(" ,") else None


_LOUD = r"(?:the |my )?(?:volume|sound|audio|music|it|mac(?:'s volume)?|my mac(?:'s volume| volume)?|computer|speakers?)"


def _volume(s: str, now: datetime, front: str) -> Op | None:
    """Louder, quieter, a number, mute. Calls: when.digits."""
    if _ASKS.match(s) or _ON_PAGE.search(s):
        return None
    t = when.digits(s.lower())
    if re.fullmatch(rf"(?:mute|silence|shush|quiet)(?: {_LOUD}| the sound| everything| my sound| my mac's sound)?|(?:turn|switch) (?:off )?(?:the )?sound(?: off)?|turn {_LOUD} off(?<!it off)(?<!music off)", t):
        return Op("volume", {"mute": True})
    if re.fullmatch(rf"(?:unmute|un-mute)(?: {_LOUD})?(?: now)?|(?:turn|switch) (?:the )?sound (?:back )?on|(?:turn|switch) (?:back )?on (?:the )?sound", t):
        return Op("volume", {"mute": False})
    m = re.fullmatch(rf"(?:(?:set|turn|put|change|bring|make|raise|lower|drop|increase|decrease|reduce)(?: up| down)? )?{_LOUD}(?: up| down)?(?: level)? ?(?:to|at) (?P<n>\d{{1,3}})(?: ?(?:%|percent))?|volume (?P<m>\d{{1,3}})(?: ?(?:%|percent))?", t)
    if m:
        n = int(m.group("n") or m.group("m"))
        return Op("volume", {"to": n}) if n <= 100 else None
    if re.fullmatch(rf"(?:(?:set|turn|put|crank) )?(?:{_LOUD} )?(?:up |all the way up|to )?(?:to )?(?:the )?(?:max|maximum|full)(?: volume)?|(?:turn|crank) {_LOUD} all the way up|full volume|as loud as (?:it goes|possible)", t):
        return Op("volume", {"to": 100})
    if re.search(r"\bhalf (?:as loud|the volume|volume)\b", t):
        return Op("volume", {"by": "half"})
    by = r"(?: by (?P<by>\d{1,2})(?: ?(?:%|percent))?| a (?:bit|little|tad|touch|notch|lot)(?: more)?| some(?: more)?| more)?"
    m = re.fullmatch(rf"(?:(?:turn|crank|bring|push) (?:up {_LOUD}|{_LOUD} up)|(?:raise|increase) {_LOUD}|{_LOUD} up|(?:a (?:bit|little) |make {_LOUD} )?louder){by}", t)
    if m:
        return Op("volume", {"by": f"+{m.group('by')}" if m.group("by") else "+"})
    m = re.fullmatch(rf"(?:(?:turn|bring) (?:down {_LOUD}|{_LOUD} down)|(?:lower|decrease|reduce) {_LOUD}|{_LOUD} down|(?:a (?:bit|little) |make {_LOUD} )?(?:quieter|softer)){by}", t)
    return Op("volume", {"by": f"-{m.group('by')}" if m.group("by") else "-"}) if m else None


def _switches(s: str, now: datetime, front: str) -> Op | None:
    """Dark mode and Wi-Fi. Calls: nothing."""
    if _ASKS.match(s):
        return None
    t = s.lower()
    mode = r"(?:the )?(?P<m>dark|light|night) ?(?:mode|theme|appearance)"
    if re.search(rf"^(?:go|make (?:it|everything|my mac)) (?P<g>dark|light)$|\b{mode}\b", t) and not re.search(r"\b(?:in|for|on) (?:chrome|safari|slack|youtube|notion|this|the page|the site|\w+\.com)\b", t):
        m = re.search(r"\b(dark|light|night)\b", t)
        off = re.search(r"\b(?:off|disable|exit|leave|stop|out of|get rid of|no more)\b", t)
        if re.search(r"\bdark\b", t) and re.search(r"\blight\b", t):
            return Op("dark", {"on": to[-1] == "dark"}) if (to := re.findall(r"\b(?:to|on|enable) (?:the )?(dark|light)\b", t)) else None
        if len(t.split()) <= 9 and (off or re.search(r"\b(?:on|enable|go|switch|back|make|use|want|put|activate|set|to|change|turn)\b", t) or re.fullmatch(mode, t)):
            return Op("dark", {"on": (m.group(1) != "light") != bool(off)})
    t = re.sub(r"[\s,]+(?:if|because|since|when) (?:it|it's|it is)\b.*$", "", t)  # "turn it back on if it's off" turned it off
    if re.search(r"\b(?:wi-?fi|wireless)\b", t) and len(t.split()) <= 8 and not re.search(r"\b(?:password|network|connect to|join|code|slow|settings|called|router)\b", t):
        off = re.search(r"\b(?:off|disable|kill|disconnect|stop|cut)\b", t)
        on = re.search(r"\b(?:on|enable|back|reconnect|start)\b", t)
        if off or on:
            return Op("wifi", {"on": not off})
    return None


def _media(s: str, now: datetime, front: str) -> Op | None:
    """Pause, play, next, previous: whatever is playing, wherever. "play <something>" is not this. Calls: nothing."""
    t = s.lower()
    thing = r"(?: (?:the |this |that |my )?(?:music|song|track|audio|playback|podcast|tune|it|spotify|apple music|playing))?"
    music = r"(?:the |this |my )?(?:music|song|track|podcast|playback)"
    if re.fullmatch(rf"(?:turn|shut|switch) (?:off {music}|{music} off)", t):
        return Op("media", {"do": "pause"})
    if re.fullmatch(rf"(?:turn|switch|bring) (?:(?:back )?on {music}|{music} (?:back )?on)", t):
        return Op("media", {"do": "play"})
    if re.fullmatch(rf"(?:pause|stop|hold){thing}|stop playing(?: (?:music|the music))?|pause (?:what's playing|everything)", t) and t not in ("stop", "stop it", "hold", "hold it", "stop playing it"):
        return Op("media", {"do": "pause"})
    if re.fullmatch(rf"(?:play|resume|unpause|continue|keep playing|start)(?: playing)?{thing}(?: again)?|(?:play|resume|continue) (?:what|where) i was (?:listening to|on)|resume (?:playing|playback)", t) and t not in ("start", "start it", "continue", "resume it", "continue it"):
        return Op("media", {"do": "play"})
    if re.fullmatch(r"(?:next|skip)(?: (?:to )?(?:the |this )?(?:next )?(?:song|track|one|tune|episode))?|(?:play|go to|skip to) (?:the )?next (?:song|track|one|tune|episode)|skip (?:it|this)", t) and t != "next one":
        return Op("media", {"do": "next"})
    if re.fullmatch(r"(?:previous|last) (?:song|track)|(?:play|go (?:back )?to) (?:the )?(?:previous|last) (?:song|track|one)|go back (?:a|one) (?:song|track)|back (?:a|one) (?:song|track)", t):
        return Op("media", {"do": "previous"})
    return None


def _screenshot(s: str, now: datetime, front: str) -> Op | None:
    """"take a screenshot (of this window)". Calls: nothing."""
    m = re.fullmatch(r"(?:(?:take|grab|get|make|capture|snap|do)(?: me)? )?(?:an? |another )?(?:screen ?shot|screen ?grab|screen capture|picture of (?:the|my) screen|capture)(?: of)?(?P<of> (?:this|the|my|that)?(?: (?:whole|entire|full|front|current|open))? ?(?:window|screen|display|app|desktop|everything))?", s, re.IGNORECASE)
    if m and s.lower() != "capture":
        return Op("screenshot", {"what": "window" if re.search(r"window|app", m.group("of") or "", re.IGNORECASE) else "screen"})
    return Op("screenshot", {"what": "window" if "window" in s.lower() else "screen"}) if re.fullmatch(r"(?:capture|screenshot|snap) (?:this|the|my)(?: whole| entire)? (?:window|screen)", s, re.IGNORECASE) else None


_NTH = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "last": 9, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5}


def _tab(s: str, now: datetime, front: str) -> Op | None:
    """New, close, reopen, next, previous, the third one. Calls: nothing."""
    t = s.lower()
    if not re.search(r"\btabs?\b", t) or re.search(r"\b(?:for|to|with|and|about|called|on) (?!the (?:next|previous|last|first|second|third|fourth|fifth|left|right)|next|previous|close|my)\w+", re.sub(r"^(?:go|switch|move|jump|get|take me|skip) (?:back |over )?to ", "", t)):
        return None
    if re.fullmatch(r"(?:open|make|start|create|give me|get|get me|i need)?(?: up)? ?(?:an?|another)? ?(?:new|fresh|blank|empty|another)(?: browser| empty| blank)? tab(?: here)?|(?:open|make) (?:another|a) tab", t):
        return Op("tab", {"do": "new"})
    if re.search(r"\b(?:reopen|re-open|bring back|restore|open again|undo clos\w+|get back)\b", t) and re.search(r"\btab\b", t):
        return Op("tab", {"do": "reopen"})
    if re.fullmatch(r"(?:close|shut|kill|get rid of) (?:this|the|that|my)?(?: current| open)? ?tab", t):
        return Op("tab", {"do": "close"})
    m = re.search(r"\b(" + "|".join(_NTH) + r")\b tab|\btab (?:number )?(\d)\b", t)
    if re.search(r"\b(?:next|right)\b.*\btab\b|\btab (?:over(?! here)|to the right)\b", t) and not m:
        return Op("tab", {"do": "next"})
    if re.search(r"\b(?:previous|left|back (?:a|one)|back to (?:the|my) last)\b.*\btab\b|\btab to the left\b", t):
        return Op("tab", {"do": "previous"})
    if m and re.match(r"^(?:go|switch|open|show|take|jump|move|select|the|tab|get)\b", t):
        return Op("tab", {"do": _NTH[m.group(1)] if m.group(1) else int(m.group(2))})
    return None


def _window(s: str, now: datetime, front: str) -> Op | None:
    """Halves, full screen, the middle, minimise, close: the window in front. Calls: nothing."""
    t = s.lower()
    win = r"(?:this|the|my|that|it|this one)?(?: (?:current|front|open))?(?: ?(?:window|app))?"
    if _ASKS.match(t) or re.search(r"\b(?:video|tab|block|column|board|slider|image|picture|text|photo|file|folder|side ?bar)\b", t):
        return None
    if re.fullmatch(rf"(?:go|make {win}|enter|put {win} (?:in|into)|switch to|turn on)? ?full ?-?screen(?: mode)?(?: {win})?", t):
        return Op("window", {"do": "fullscreen"})
    if re.fullmatch(r"(?:exit|leave|get out of|quit|end|stop|turn off) full ?-?screen(?: mode)?", t):
        return Op("window", {"do": "unfullscreen"})
    if re.fullmatch(rf"(?:maximi[sz]e|zoom)(?: {win})?|make {win} (?:fill (?:the|my) (?:whole )?screen|(?:as )?big(?: as possible)?|bigger than that|huge)|fill (?:the|my) (?:whole )?screen(?: with {win})?", t):
        return Op("window", {"do": "fill"})
    if re.fullmatch(rf"minimi[sz]e(?: {win})?|(?:put|send) {win} (?:in|to) the dock", t):
        return Op("window", {"do": "minimise"})
    if re.fullmatch(r"(?:close|shut)(?: (?:this|the|that|my))?(?: (?:current|front))? window|close (?:this|it) window", t):
        return Op("window", {"do": "close"})
    if re.fullmatch(rf"(?:put |move |place )?{win} ?(?:in|to|into) the (?:middle|cent(?:er|re))(?: of (?:the|my) screen)?|cent(?:er|re)(?: {win})", t):
        return Op("window", {"do": "centre"})
    m = re.fullmatch(rf"(?:(?:put|move|snap|place|send|tile|dock|throw|stick) )?{win} ?(?:on|to|in|at|onto)(?: the| my)? (?P<side>left|right|top|bottom)(?: (?:half|side|hand side|edge))?(?: of (?:the|my) screen)?|(?P<b>left|right|top|bottom) half", t)
    if m:
        return Op("window", {"do": m.group("side") or m.group("b")})
    if re.fullmatch(rf"(?:put|move|send|throw) {win} ?(?:on|to|onto) (?:the|my) (?:other|second|next) (?:screen|monitor|display)", t):
        return Op("window", {"do": "next display"})
    return None


_NAME = r"[\w'&()+,-]+(?:[ .][\w'&()+,-]+){0,7}"
_THIS = re.compile(r"^(?:this|that|it|the selected|this one)(?: (?:file|folder|document|one|thing|item|pdf|picture|photo|image|selected file))?$", re.IGNORECASE)
_EXT = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|png|jpe?g|gif|heic|mov|mp[34]|m4a|wav|zip|dmg|pages|numbers|key|rtf|html?|json|py|swift|psd|ai|svg)\b", re.IGNORECASE)


def _place(s: str) -> tuple[str, str]:
    """"the beach photo from downloads" -> ("the beach photo", "Downloads"). Calls: nothing."""
    m = re.search(r"\s+(?:in|on|from|inside|out of)\s+(?:my |the )?(desktop|documents|downloads|pictures|music|movies|home folder)(?: folder)?$", s, re.IGNORECASE)
    return (s[: m.start()], FOLDERS[m.group(1).lower()]) if m else (s, "")


def _what(s: str) -> str | None:
    """What a file is called in the words: "this", or its name without the words around it. None when it can't be a file.
    Calls: _t."""
    s = _t(s)
    if _THIS.match(s):
        return "this"
    s = re.sub(r"^(?:the |my |a |that )?(?:(?:file|folder|document|pdf|picture|photo|image) )?(?:called|named|titled) ", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^(?:the |my |that |this (?=.*\.\w{2,5}$))", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^(?:file|folder|document) (?=\S)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"(?<=\w) (?:file|folder|document)$", "", s, flags=re.IGNORECASE)
    if not s or re.match(r"^(?:it|them|these|those|everything|all|both|one|first|second|third|fourth|last|next)\b", s, re.IGNORECASE):
        return None
    return s


def _filish(s: str, front: str) -> bool:
    """Do the words speak of a file: an ending, the word itself, a folder of the Mac, or the Finder in front? Calls: nothing."""
    return bool(_EXT.search(s) or re.search(r"\b(?:files?|folders?|documents?|pdfs?|photos?|pictures?|images?|screenshots?|desktop|downloads|trash|bin)\b", s, re.IGNORECASE) or front == "Finder")


def _file(s: str, now: datetime, front: str) -> Op | None:
    """Rename, move, copy, new folder, trash, find, open the latest. "This" is what is selected in the Finder: only when the Finder is in
    front, or the words speak of a file. Calls: _file_op, _filish."""
    op = _file_op(s, now, front)
    if op is None or op.op in ("file.folder", "file.find", "file.open") or _filish(s, front):
        return op
    return None


def _file_op(s: str, now: datetime, front: str) -> Op | None:
    """Calls: _what, _place, _filish."""
    if _ON_PAGE.search(re.sub(r"\b(?:title|message|video|song|result|row|slide)s?\b(?=\.)", "", s)) and not _EXT.search(s) and not re.search(r"\b(?:files?|folders?|downloads|desktop|documents)\b", s, re.IGNORECASE):
        return None
    m = re.match(r"^rename (?P<a>.+?) (?:to|as|into) (?P<b>.+)$|^call (?P<c>this(?: \w+)?|it|that(?: \w+)?|the file|the folder|the selected \w+) (?P<d>.+?)(?: instead)?$|^change the (?:file ?)?name of (?P<e>.+?) to (?P<f>.+)$", s, re.IGNORECASE)
    if m:
        g = m.groupdict()
        a, b = _what(g["a"] or g["c"] or g["e"]), _t(g["b"] or g["d"] or g["f"])
        return Op("file.rename", {"what": a, "to": b}) if a and b and not _MORE.search(b) else None
    m = re.match(r"^(?:make|create|add|new|start)(?: me)?(?: an?| another)?(?: new)? folder\b\s*(?P<rest>.*)$", s, re.IGNORECASE)
    if m:
        rest, where = m.group("rest"), ""
        f = re.match(r"^(?:in|on|inside|onto|to|into) (?:my |the )?(desktop|documents|downloads|pictures|music|movies)(?: folder)?\b\s*(.*)$", rest, re.IGNORECASE)
        if f:
            where, rest = FOLDERS[f.group(1).lower()], f.group(2)
        else:
            rest, where = _place(rest)
        rest = re.sub(r"\s+(?:here|in here)$|^(?:here|in here)\b\s*", "", rest, flags=re.IGNORECASE)
        name = _t(re.sub(r"^(?:called|named|titled|with the name|for)\s+", "", rest, flags=re.IGNORECASE))
        return Op("file.folder", {"name": name, **({"folder": where} if where else {})}) if not _MORE.search(name) and name else None
    m = re.match(r"^(?:(?:delete|trash|bin|remove|get rid of|throw away|throw out|toss) (?P<a>.+?)(?: away)?|(?:throw|toss|chuck) (?P<c>.+?) (?:away|out)|(?:move|put|throw|drag|send|toss|chuck) (?P<b>.+?) (?:in|to|into|away in) (?:the )?(?:trash|bin))$", s, re.IGNORECASE)
    if m and _filish(s, front):
        a, where = _place(m.group("a") or m.group("b") or m.group("c"))
        a = _what(a)
        return Op("file.trash", {"what": a, **({"folder": where} if where else {})}) if a and not re.search(r"\b(?:trash|bin)$", a, re.IGNORECASE) else None
    m = re.match(r"^(?:duplicate|make a (?:copy|duplicate) of|copy) (?P<a>.+)$", s, re.IGNORECASE)
    if m and _filish(s, front):
        a, to = m.group("a"), ""
        t = re.search(r"\s+(?:to|into|onto|in|on) (?:my |the )?(?P<to>[\w' -]+?)(?: folder)?$", a, re.IGNORECASE)
        if t:
            a, to = a[: t.start()], FOLDERS.get(t.group("to").lower(), t.group("to"))
        a = _what(a)
        return Op("file.copy", {"what": a, **({"to": to} if to else {})}) if a else None
    m = re.match(r"^(?:move|put|drag|send|file) (?P<a>.+?) (?:to|into|in|inside|onto|on) (?:my |the )?(?P<to>[\w' -]+?)(?P<f> folder)?$", s, re.IGNORECASE)
    if m and re.search(r"\b(?:trash|bin)\b", m.group("to"), re.IGNORECASE):
        return Op("file.trash", {"what": a}) if (a := _what(m.group("a"))) and _filish(s, front) else None
    if m and (m.group("f") or m.group("to").lower() in FOLDERS or _EXT.search(m.group("a"))) and (_filish(s, front)):
        a, where = _place(m.group("a"))
        a = _what(a)
        return Op("file.move", {"what": a, "to": FOLDERS.get(m.group("to").lower(), m.group("to")), **({"folder": where} if where else {})}) if a and not when.read(m.group("to"), now) else None
    # the newest: "open my latest download", "open the last thing I downloaded", "open the newest pdf in documents"
    new = r"(?:latest|newest|most recent|last)"
    m = re.match(rf"^(?:open|show me|pull up|bring up)(?: up)? (?:the |my )?{new} (?P<k>[\w ]+?)(?: (?:in|on|from) (?:my |the )?(?P<f>desktop|documents|downloads|pictures)(?: folder)?)?(?: i (?P<v>downloaded|took|saved|made))?$", s, re.IGNORECASE)
    if m:
        k, f, v = m.group("k").lower().strip(), (m.group("f") or "").lower(), (m.group("v") or "").lower()
        folder = FOLDERS.get(f, "Downloads" if v == "downloaded" or k in ("download", "downloaded file", "downloads") else "")
        k = re.sub(r"^(?:thing|file|download(?:ed file)?s?|item|one|document)$", "", k)
        if k and k.rstrip("s") not in KINDS and k not in KINDS:
            return None
        if not k and not folder:
            return None
        kind = KINDS.get(k, KINDS.get(k.rstrip("s"), ""))
        return Op("file.open", {"what": "latest", **({"kind": kind} if kind else {}), **({"folder": folder} if folder else {})})
    m = re.match(r"^(?:find(?: me)?|locate|look for|search for|where(?:'s| is| did i (?:put|save)| are)|show me) (?P<a>.+)$", s, re.IGNORECASE)
    if m and not re.search(r"\b(?:online|on the web|on google|flights?|near me|button|setting|video|videos|recipe|website)\b", s, re.IGNORECASE):
        a, where = _place(m.group("a"))
        k = re.match(rf"^(?:the |my |a |that |all (?:my |the )?)?(?P<k>{'|'.join(KINDS)}|file|files) (?:about|called|named|with|on|for|of|from)\s+(?P<n>.+)$", a, re.IGNORECASE)
        spoken = re.search(r"\bwhere did i (?:put|save)\b", s, re.IGNORECASE)
        if k:
            kind = KINDS.get(k.group("k").lower(), "")
            return Op("file.find", {"what": _what(k.group("n")) or _t(k.group("n")), **({"kind": kind} if kind else {}), **({"folder": where} if where else {})})
        if _EXT.search(a) or where or spoken or re.search(r"\b(?:file|folder|document)\b", a, re.IGNORECASE):
            a = _what(a)
            return Op("file.find", {"what": a, **({"folder": where} if where else {})}) if a and a != "this" else None
    m = re.match(r"^open (?P<a>.+)$", s, re.IGNORECASE)
    if m and (_EXT.search(m.group("a")) or re.match(r"^(?:the |my )?(?:file|folder|document) (?:called|named) ", m.group("a"), re.IGNORECASE)) and "://" not in s and not _MORE.search(s):
        a, where = _place(m.group("a"))
        a = _what(a)
        return Op("file.open", {"what": a, **({"folder": where} if where else {})}) if a and a != "this" else None
    return None


def _app(s: str, now: datetime, front: str) -> Op | None:
    """Switching to, quitting and hiding apps. "open X" stays with actions.direct_open. Calls: nothing."""
    m = re.match(r"^(?:switch|change|go|flip|jump|swap)(?: over| back)* to (?:the )?(?P<n>[\w.+-]+(?: [\w.+-]+){0,2})(?: app)?$", s, re.IGNORECASE)
    if m and re.match(r"^(?:switch|change|flip|swap)", s, re.IGNORECASE) and not re.search(r"\b(?:tab|window|mode|page|slide|the|view|light|dark|account|desktop|space|language|english|spanish|french|german)\b", m.group("n"), re.IGNORECASE) and not re.search(r"\.\w{2,}$", m.group("n")):
        return Op("app", {"do": "open", "name": BROWSERS.get(m.group("n").lower(), m.group("n"))})
    m = re.match(r"^(?P<v>quit|exit|close down|shut down|force quit|kill|hide)(?: out of)? (?:the )?(?P<n>[\w.+-]+(?: [\w.+-]+){0,2}?)(?: app)?(?: for now| completely)?$", s, re.IGNORECASE)
    if m and not re.search(r"\b(?:it|this|that|tab|window|page|mac|computer|full ?screen|everything|all|sidebar|side bar|timer|toolbar|menu|dock|wifi|wi-fi|sound|music|popup|banner|notification|my)\b", m.group("n"), re.IGNORECASE):
        v = m.group("v").lower()
        return Op("app", {"do": "hide" if v == "hide" else "quit", "name": BROWSERS.get(m.group("n").lower(), m.group("n"))}) if v != "force quit" else None
    return None


# ------------------------------------------------------------------ doing it
@dataclass
class Done:
    """How it went, for the turn. say: what Clack says. undo: how to take it back. question, choices, op: which one did they mean?
    screen: there is no direct way here, the act loop has to do it. Calls: nothing."""

    say: str = ""
    ok: bool = False
    undo: P.DirectUndo | None = None
    choices: list[str] = field(default_factory=list)
    op: Op | None = None
    screen: bool = False


SETTINGS = {"reminders": "Reminders", "calendar": "Calendars", "files": "Files and Folders", "notes": "Automation", "finder": "Automation", "system events": "Automation", "accessibility": "Accessibility",
            "screen": "Screen Recording"}


async def run(op: Op, ask, permit, now: datetime | None = None) -> Done:
    """Do one direct action: find what it is about, ask first if it throws something away, do it, compare what was read back
    with what was wanted. ask(msg, timeout) is the shell; permit(risk) the question. Calls: guard.direct_risk, verified, said, sorry."""
    now = now or datetime.now()
    args = dict(op.args)
    if op.op == "undo":  # what the shell gave along with the last result
        res = await ask(P.DirectRequest(request_id=_id(), op=args["op"], args=args["args"]), 20)
        return Done(said(op, res.data, now), ok=True) if res.ok else Done("I couldn't put that back. " + (sorry(op, res) if res.error == "access_denied" else "Please have a look."))
    if guard.direct_risk(op.op, "") is not None:  # the question names the very thing, so find it first
        found = await ask(P.DirectRequest(request_id=_id(), op=op.op, args=args, dry=True), 10)
        if not found.ok:
            return _failed(op, found, now)
        name = str(found.data.get("name") or args.get("what", ""))
        if not await permit(guard.direct_risk(op.op, name)):
            return Done("Okay, I won't.")
        args = {**args, **{k: found.data[k] for k in ("path",) if k in found.data}}
    res = await ask(P.DirectRequest(request_id=_id(), op=op.op, args=args), 20)
    if not res.ok:
        return _failed(op, res, now)
    if not verified(op, res.data):
        log.warning("direct %s: read back something else than asked", op.op)
        return Done(f"I tried to {_DOING.get(op.op, 'do that')}, but it doesn't look right when I check it. Please have a look.")
    return Done(said(op, res.data, now), ok=True, undo=res.undo)


def _failed(op: Op, res: P.DirectResult, now: datetime) -> Done:
    """Why it was not done, and what helps. Calls: sorry."""
    if res.error == "not_supported":
        return Done(screen=True, op=op)
    if res.error == "ambiguous" and res.choices:
        names = res.choices[:4]
        listed = ", ".join(names[:-1]) + f" or {names[-1]}"
        return Done(f"Which one: {listed}?", choices=names, op=op)
    return Done(sorry(op, res), op=op)


def verified(op: Op, data: dict[str, Any]) -> bool:
    """Does what was read back show what was asked for? Calls: nothing."""
    a = op.args

    def same(x, y) -> bool:
        return " ".join(str(x).lower().split()) == " ".join(str(y).lower().split())

    match op.op:
        case "reminder.add":
            return same(data.get("title"), a["title"]) and data.get("due", "") == a.get("due", "")
        case "reminder.done":
            return data.get("completed") is True
        case "reminder.move":
            return str(data.get("due", "")).startswith(a["due"])  # only a day was said: the hour stays
        case "event.add":
            return same(data.get("title"), a["title"]) and str(data.get("start", "")).startswith(a["start"]) and ("end" not in a or data.get("end") == a["end"])
        case "event.move":
            return str(data.get("start", "")).startswith(a["start"])
        case "note.add":
            return "".join(a["text"].lower().split()) in "".join(str(data.get("text", "")).lower().split())
        case "file.rename":
            return data.get("exists") is True and str(data.get("name", "")).lower().startswith(a["to"].lower())
        case "file.move" | "file.copy" | "file.folder" | "file.trash" | "file.open" | "file.find" | "screenshot":
            return data.get("exists") is True
        case "volume":
            if "mute" in a:
                return data.get("muted") is a["mute"]
            return "level" in data and ("to" not in a or abs(int(data["level"]) - a["to"]) <= 3)
        case "dark" | "wifi":
            return data.get("on") is a["on"]
        case "media":
            return data.get("playing") is (a["do"] == "play") if a["do"] in ("pause", "play") else data.get("done") is True
        case "timer":
            return data.get("cancelled", 0) > 0 if a.get("cancel") else data.get("seconds") == a["seconds"]
        case "window" | "tab" | "app" | "mail.draft":
            return data.get("done") is True
    return bool(data.get("done"))


_DOING = {"reminder.add": "add that reminder", "reminder.done": "tick that off", "reminder.move": "move that reminder", "event.add": "add that event", "event.move": "move that event", "note.add": "write that note",
          "file.rename": "rename it", "file.move": "move it", "file.copy": "copy it", "file.folder": "make that folder", "file.trash": "move it to the Trash", "volume": "change the volume", "dark": "change the appearance",
          "wifi": "switch the Wi-Fi", "media": "do that", "timer": "set that timer", "screenshot": "take that screenshot", "window": "move the window", "tab": "do that with the tab", "app": "do that",
          "mail.draft": "start that e-mail", "file.open": "open it", "file.find": "find it"}


def _span(n: float) -> str:
    """"5 minutes", "1 hour 30 minutes". Calls: nothing."""
    h, m, s = int(n) // 3600, int(n) % 3600 // 60, int(n) % 60
    return " ".join(f"{v} {u}{'s' if v != 1 else ''}" for v, u in ((h, "hour"), (m, "minute"), (s, "second")) if v)


def said(op: Op, d: dict[str, Any], now: datetime) -> str:
    """What Clack says when it is done, from what was read back. Calls: when.spoken."""
    a, name = op.args, str(d.get("name") or d.get("title") or "")
    match op.op:
        case "reminder.add":
            at = when.spoken(str(d.get("due", "")), now)
            return f"Okay, I'll remind you {at}: {d['title']}." if at else f"{d['title'][0].upper() + d['title'][1:]} is on your reminders."
        case "reminder.done":
            return f"{name} is ticked off."
        case "reminder.move":
            return f"I'll remind you {when.spoken(d['due'], now)} instead: {name}."
        case "event.add":
            return f"{name[0].upper() + name[1:]} is on your calendar {when.spoken(d['start'], now)}."
        case "event.move":
            return f"{name} is {when.spoken(d['start'], now)} now."
        case "note.add":
            return "It's in your notes."
        case "file.rename":
            return f"It's called {name} now."
        case "file.move":
            return f"{name} is in {d.get('folder', a['to'])} now."
        case "file.copy":
            return f"The copy is called {name}" + (f", in {d['folder']}." if a.get("to") else ".")
        case "file.folder":
            return f"The folder {name} is there."
        case "file.trash":
            return f"{name} is in the Trash."
        case "file.open":
            return f"Here's {name}."
        case "file.find":
            n = int(d.get("count", 1))
            return f"Here's {name}, in {d.get('folder', 'your home folder')}." if n == 1 else f"I found {n}. The best match is {name}, in {d.get('folder', 'your home folder')}."
        case "volume":
            return "Muted." if d.get("muted") else f"Volume at {d.get('level')}."
        case "dark":
            return "Dark mode is on." if d["on"] else "Light mode is on."
        case "wifi":
            return f"Wi-Fi is {'on' if d['on'] else 'off'}."
        case "media":
            return {"pause": "Paused.", "play": "Playing.", "next": "Next one.", "previous": "The one before."}[a["do"]]
        case "timer":
            return "The timer is off." if a.get("cancel") else f"{_span(d['seconds'])}, starting now."
        case "screenshot":
            return f"The screenshot is in {d.get('folder', 'your screenshots folder')}."
        case "app":
            return {"open": f"Here's {name or a['name']}.", "quit": f"{name or a['name']} is closed.", "hide": f"{name or a['name']} is hidden."}[a["do"]]
        case "mail.draft":
            return f"The draft to {a['to']} is ready. I haven't sent it."
        case "undo":
            return "It's back the way it was."
    return "Done."


def sorry(op: Op, res: P.DirectResult) -> str:
    """Why it was not done and what to do next, in a sentence or two. Never a raw error. Calls: nothing."""
    what = str(op.args.get("what") or op.args.get("title") or op.args.get("name") or op.args.get("to") or "that")
    e = res.error or ""
    if e == "access_denied":
        to = str(res.data.get("what", "")).lower()
        return f"I'm not allowed to do that yet. Turn on Clack under {SETTINGS.get(to, 'Privacy and Security')} in System Settings, Privacy and Security, then ask me again."
    if e == "not_found":
        if op.op.startswith("reminder"):
            return f"I couldn't find a reminder about {what}."
        if op.op.startswith("event"):
            return f"I couldn't find {what} on your calendar."
        if op.op == "app":
            return f"{what} isn't running." if op.args.get("do") in ("quit", "hide") else f"I couldn't find an app called {what}."
        if what == "this":
            return "Nothing is selected in the Finder. Click the file first, then ask me again."
        missing = str(res.data.get("missing") or what)
        return "There is nothing there yet." if missing == "latest" else f"I couldn't find anything called {missing}."
    if e == "exists":
        return f"There is already something called {res.data.get('name', op.args.get('to', 'that'))} there, so I left it."
    if e == "nothing_playing":
        return "Nothing is playing right now."
    if e == "no_timer":
        return "There is no timer running."
    if e == "unsaved":
        return f"{what} is asking about unsaved changes. Have a look, then it will close."
    if e == "timeout":
        return (f"Your Mac didn't answer in time, so I don't know if it worked. If it is asking for your permission, please answer that first. "
                f"Then check before asking me to {_DOING.get(op.op, 'do it')} again.")
    return res.data.get("say") or f"I couldn't {_DOING.get(op.op, 'do that')}."


def choose(text: str, choices: list[str]) -> int | None:
    """Which of the names they were asked about: "the second one", "the one in Documents", "report final". None when it is no answer.
    Calls: re."""
    t = clean(text).lower().strip(" .!?")
    for words, n in ((("first", "1st", "former"), 0), (("second", "2nd"), 1), (("third", "3rd"), 2), (("fourth", "4th"), 3), (("last", "latter"), len(choices) - 1)):
        if re.search(rf"\b(?:{'|'.join(words)})\b", t) and len(t.split()) <= 5:
            return n if n < len(choices) else None
    ws = [w for w in re.findall(r"\w+", t) if w not in ("the", "one", "in", "called", "file", "folder", "please", "it", "s", "that", "my")]
    if not ws:
        return None
    hits = [sum(w in re.findall(r"\w+", c.lower()) for w in ws) for c in choices]
    best = max(hits)
    return hits.index(best) if best and hits.count(best) == 1 else None


def _id() -> str:
    """Calls: uuid."""
    return f"dir_{uuid.uuid4().hex[:8]}"


# ------------------------------------------------------------------ words that do not come apart


_WRITES = (_undo, _reminder, _event, _note, _mail)  # they keep the user's words, so those come first as they were said
_DOES = (_timer, _volume, _switches, _media, _screenshot, _tab, _window, _file, _app)


@dataclass(frozen=True)
class Kind:
    """One kind of command for the model to take apart. names: the words that name it. ask: the fields, each with what to put there. op: from
    the checked fields to the action, None when they do not make one. Calls: nothing."""

    names: str
    ask: dict[str, str]
    op: Any
    all_of_it: bool = False  # nothing is copied, only chosen: then every word has to belong to the command (_strangers)


def _one_of(**words: str) -> tuple[str, dict[str, str]]:
    """A field with fixed answers, and the words that have to have been said for each: the model chooses, the words decide."""
    return "one of: " + ", ".join(k.replace("_", " ") for k in words), {k.replace("_", " "): v for k, v in words.items()}


_UP, _DOWN = r"\b(?:up|raise|rais\w+|increas\w+|louder|higher|more|boost\w*|bump\w*|crank\w*)\b", r"\b(?:down|lower\w*|decreas\w+|reduc\w+|quieter|softer|less|drop\w*)\b"
_OFF, _ON = r"\b(?:off|disabl\w+|disconnect\w*|kill|cut|stop)\b", r"\b(?:on|back|enabl\w+|reconnect\w*|connect)\b"
CHOICES = {
    "volume": _one_of(up=_UP, down=_DOWN, set=r"\d|percent|half|max\w*|full", mute=r"\b(?:mut\w+|silen\w+|quiet|sound off|shut)\b", unmute=r"\b(?:unmut\w+|un-mut\w+|sound (?:back )?on|silenced?)\b"),
    "media": _one_of(pause=r"\b(?:paus\w+|stop\w*|halt|quiet)\b", play=r"\b(?:play\w*|resum\w+|continu\w+|start\w*|unpaus\w+)\b", next=r"\b(?:next|skip\w*)\b", previous=r"\b(?:previous|last|back|before)\b"),
    "timer": _one_of(start=r"\d|\b(?:minute|second|hour)s?\b", cancel=r"\b(?:cancel\w*|stop\w*|kill\w*|end|off|clear|delete|knock|turn)\b"),
    "of": _one_of(window=r"\b(?:window|app)\b", screen=r""),
    "window": _one_of(left=r"\bleft\b", right=r"\bright\b", top=r"\btop\b", bottom=r"\bbottom\b", fill=r"\b(?:maximi\w+|fill|big\w*|whole)\b", fullscreen=r"\bfull ?-?screen\b", minimise=r"\b(?:minimi\w+|dock|hide)\b", close=r"\b(?:clos\w+|shut)\b",
                      centre=r"\b(?:cent\w+|middle)\b", next_display=r"\b(?:other|second|next) (?:screen|monitor|display)\b"),
    "tab": _one_of(new=r"\b(?:new|another|fresh|blank|empty)\b", close=r"\b(?:clos\w+|shut\w*|kill|rid)\b", reopen=r"\b(?:reopen|re-open|again|back|restore)\b", next=r"\bnext\b", previous=r"\b(?:previous|left|before|last)\b"),
    "mode": _one_of(dark=r"\bdark\b", light=r"\blight\b"), "wifi": _one_of(on=_ON, off=_OFF),
}
_TITLE = "what it is about, in the user's own words, without the time"
_WHEN = 'the words about the day and time, exactly as said, "" if none'


def _volume_of(a: dict) -> Op | None:
    """Calls: when.digits."""
    n = re.search(r"\d{1,3}", when.digits(a.get("percent", "").lower()))
    if n and int(n.group(0)) <= 100:
        return Op("volume", {"to": int(n.group(0))})
    return {"mute": Op("volume", {"mute": True}), "unmute": Op("volume", {"mute": False}), "up": Op("volume", {"by": "+"}), "down": Op("volume", {"by": "-"})}.get(a.get("volume", ""))


def _timer_of(a: dict) -> Op | None:
    """Calls: when.seconds."""
    n = when.seconds(a.get("length", ""))
    return Op("timer", {"cancel": True}) if a.get("timer") == "cancel" else Op("timer", {"seconds": int(n)}) if n else None


def _copied(op: str, *need: str) -> Any:
    """An action whose fields are the ones asked for; `need` must be there. Calls: nothing."""
    return lambda a: Op(op, {k: v for k, v in a.items() if v}) if all(a.get(k) for k in need) else None


def _folder_of(a: dict) -> Op | None:
    return Op("file.folder", {"name": a["name"], **({"folder": FOLDERS[a["folder"].lower()]} if a.get("folder", "").lower() in FOLDERS else {})}) if a.get("name") else None


def _file_to(op: str) -> Any:
    """Moving and copying: the place as the Mac calls it. Calls: _what."""
    def make(a: dict) -> Op | None:
        what, to = _what(a.get("what", "")), re.sub(r"^(?:the |my )+| (?:folder|directory)$", "", a.get("to", ""), flags=re.IGNORECASE)
        return Op(op, {"what": what, "to": FOLDERS.get(to.lower(), to)}) if what and to else None
    return make


def _files(op: str) -> Any:
    return lambda a: Op(op, {"what": what}) if (what := _what(a.get("what", ""))) else None


_FILE = "the file they mean, as they called it"
KINDS_OF = {
    "reminder.done": Kind(r"\b(?:reminders?|to-?dos?)\b.*\b(?:done|complete\w*|finished|off)\b|\b(?:done|complete\w*|finished|off)\b.*\b(?:reminders?|to-?dos?)\b", {"title": "the reminder that is done, in the user's own words"}, _copied("reminder.done", "title")),
    "reminder.move": Kind(r"^(?!.*\b(?:an?|another) (?:reminder|notification|alert)\b)(?:.*\b(?:mov\w+|chang\w+|reschedul\w+|push\w*|postpon\w+|reposition|shift\w*|set it|adjust\w*|alter\w*|modif\w+|updat\w+|switch\w*)\b.*\b(?:reminder|notification|alert)\b.*\b(?:to|for|until|on)\b|.*\breminder\b.*\b(?:mov\w+|chang\w+|set it|push it) )", {"title": "which reminder, in the user's own words, without the new time", "when": "the new day and time, exactly as said"},
                          _copied("reminder.move", "title", "due")),
    "reminder.add": Kind(r"^(?!.*\bremind me (?:what|how|why|who|where|when|which|if|of)\b).*\b(?:remind(?:ers?|ed)?|don't let me forget|notification|alert)\b", {"title": _TITLE, "when": _WHEN}, _copied("reminder.add", "title")),
    "event.move": Kind(r"\b(?:mov\w+|chang\w+|reschedul\w+|push\w*|postpon\w+|transfer|shift\w*|updat\w+)\b.*\b(?:appointment|meeting|event|call|lunch|dinner)\b.*\b(?:to|for|until)\b", {"title": "which event, in the user's own words, without the new time", "when": "the new day and time, exactly as said"},
                       _copied("event.move", "title", "start")),
    "event.add": Kind(r"\b(?:calendar|appointment|schedul\w+)\b|\b(?:book|set up|plan|put down|pencil in)\b.*\b(?:day|tomorrow|tonight)\b.*\b(?:at|for)\b", {"title": _TITLE, "when": _WHEN}, _copied("event.add", "title", "start")),
    "mail.draft": Kind(r"^(?!send\b).*\b(?:draft\w*|e-?mail|mail|message|note)\b.*@", {"to": "the e-mail address", "subject": 'what it is about, "" if not said', "body": 'what it should say, "" if not said'}, _copied("mail.draft", "to")),
    "note.add": Kind(r"\bnote\b.*\b(?:that|say\w*|stat\w+|indicat\w+|read\w*|with)\b|\b(?:jot|write) (?:this |that |an? note )?(?:down|stating|saying)\b", {"text": "what to write down"}, _copied("note.add", "text")),
    "file.rename": Kind(r"\brenam\w+\b|\bchange .+\.\w{2,5} to\b", {"what": _FILE, "to": "the new name"}, _copied("file.rename", "what", "to")),
    "file.trash": Kind(r"\b(?:trash\w*|bin)\b|\b(?:delet\w+|toss\w*|throw\w*)\b.*\.\w{2,5}\b", {"what": _FILE}, _files("file.trash")),
    "file.copy": Kind(r"\b(?:cop(?:y|ies|ying)|duplicat\w+)\b.*(?:\.\w{2,5}\b|\bfile\b)", {"what": _FILE, "to": 'the folder it goes to, "" if not said'}, lambda a: _file_to("file.copy")(a) if a.get("to") else _files("file.copy")(a)),
    "file.folder": Kind(r"\bfolder\b.*\b(?:call\w*|nam\w+|label\w*|titled)\b|\bnew folder\b", {"name": "the name of the new folder", "folder": 'where: desktop, documents, downloads, or "" if not said'}, _folder_of),
    "file.find": Kind(r"\b(?:find|locate|search|looking for|look for)\b.*\.\w{2,5}\b", {"what": _FILE}, _files("file.find")),
    "file.open": Kind(r"\bopen\b.*\.\w{2,5}\b", {"what": _FILE}, _files("file.open")),
    "file.move": Kind(r"\b(?:mov\w+|put\w*|plac\w+|transfer\w*)\b.*\b(?:folder|desktop|documents|downloads)\b", {"what": _FILE, "to": "the folder it goes to"}, _file_to("file.move")),
    "timer": Kind(r"\btimer\b", {"timer": CHOICES["timer"][0], "length": 'how long, exactly as said, "" if not said'}, _timer_of, all_of_it=True),
    "screenshot": Kind(r"\bscreen ?shot\w*\b", {"of": CHOICES["of"][0]}, lambda a: Op("screenshot", {"what": a.get("of") or "screen"}), all_of_it=True),
    "wifi": Kind(r"\bwi-?fi\b", {"wifi": CHOICES["wifi"][0]}, lambda a: Op("wifi", {"on": a["wifi"] == "on"}) if a.get("wifi") else None, all_of_it=True),
    "dark": Kind(r"\b(?:dark|light) (?:mode|theme)\b", {"mode": CHOICES["mode"][0]}, lambda a: Op("dark", {"on": a["mode"] == "dark"}) if a.get("mode") else None, all_of_it=True),
    "volume": Kind(r"\b(?:volume|sound|audio|mut\w+|unmut\w+|louder|quieter|silenced?)\b", {"volume": CHOICES["volume"][0], "percent": 'the number they said, "" if none'}, _volume_of, all_of_it=True),
    "tab": Kind(r"\btab\b", {"tab": CHOICES["tab"][0]}, lambda a: Op("tab", {"do": a["tab"]}) if a.get("tab") else None, all_of_it=True),
    "window": Kind(r"\bwindow\b|\bfull ?-?screen\b", {"window": CHOICES["window"][0]}, lambda a: Op("window", {"do": a["window"]}) if a.get("window") else None, all_of_it=True),
    "media": Kind(r"\b(?:music|song|track|playing|podcast|playback)\b", {"media": CHOICES["media"][0]}, lambda a: Op("media", {"do": a["media"]}) if a.get("media") else None, all_of_it=True),
    "app": Kind(r"\b(?:quit\w*|exit\w*|kill\w*|shut\w* down|clos\w+|turn\w* off|stop\w*) (?:the |my )?\w", {"name": "the app to quit, as they called it"}, lambda a: Op("app", {"do": "quit", "name": a["name"]}) if a.get("name") and not re.match(r"(?:close|quit|exit|kill|stop|it|this|that)\b", a["name"], re.IGNORECASE) else None),
}
FILL_PROMPT = """Take a short command to a Mac apart. Answer with the JSON object you are shown, filled in.
Copy the user's words, never make any up; leave out politeness and filler. "one of" means: answer with one of those words.
If it is a question, or asks for something else or for more, write "none" into the first field."""


# After "hey" or "so" these begin a remark, not an order.
_TALK = re.compile(r"^(?:i|you|he|she|it|we|they|this|that|these|those|there|my|your|the|an?|if|because|no|yes|yeah|not|thanks|explain|describe|summari[sz]e|compare|draw|sketch|help)\b", re.IGNORECASE)


_OURS = set("""the a an my this that it its your our to of on in into onto at for from by with me us now again back all way over just exactly level current front whole entire full own be is are was so and
    open close make put set turn get give take start create place move shift switch go change bring do use have want need let push throw send stick snap hit press play mac computer laptop display screen monitor
    half side edge corner percent bit little lot much some please one here there browser app window mode theme everything setting settings button want""".split())


# "Pop off that reminder and mark it as finished", "I need a note where it says ...": an order, though it does not begin like one.
_VERBS_IN = r"\b(?:remind|set|add|added|mark|give me|give|make|made|need|write|update|change|move|rename|delete|remove|generate|create|book|schedule|plan|find|open|draft)\b"


def _strangers(core: str, kind: Kind) -> list[str]:
    """Words that are not part of a command that only has choices: "open a new tab for Krillian" is more than a new tab. Calls: nothing."""
    known = [kind.names, *(rx for f in kind.ask if f in CHOICES for rx in CHOICES[f][1].values() if rx)]
    if re.search(r"\b(?:this|that|it|them|link|page) (?:in|into|to) (?:an?|the|another) (?:new |other )?(?:tab|window)\b", core, re.IGNORECASE):
        return ["this"]
    return [w for w in re.findall(r"[a-z][\w'-]*", re.sub(r"\d+|\b(?:an?|one|two|three|four|five|ten|fifteen|twenty|thirty|half)\b", " ", core.lower())) if w not in _OURS and not when.seconds(f"5 {w}") and not any(re.search(rx, w, re.IGNORECASE) for rx in known)]


def unclear(text: str, front: str = "") -> str | None:
    """Words that name a direct action whose parts parse() could not tell apart: its name in KINDS_OF. None for questions, for anything about
    a page, for a command with more in it than that, and for words that ask for nothing. Calls: bare, intent.is_order, _strangers, _filish."""
    core = bare(clean(text))
    asked = is_order(core) or _BEFORE.match(text.strip()) is not None and _TALK.match(core) is None or re.match(r"^(?:don't let me|i need|i have to|reminder|alert|do a|hit|snap|bump|pick|raise|adjust|mute|unmute|skip|move on|draft|put together|write|minimi[sz]e)\b", core, re.IGNORECASE)
    if _ASKS.match(core) or len(core.split()) > 40:
        return None
    for name, k in KINDS_OF.items():
        if re.search(k.names, core, re.IGNORECASE):
            if not asked and (k.all_of_it or name == "app" or not re.search(_VERBS_IN, core, re.IGNORECASE)):
                return None
            on_page = name not in ("mail.draft", "note.add") and _ON_PAGE.search(core) and not _EXT.search(core)
            more = _MORE.search(shorter(core)) or k.all_of_it and _strangers(core, k) or name.startswith("file.") and not _filish(core, front)
            return None if on_page or more else name
    return None


async def fill(text: str, engine, now: datetime | None = None, front: str = "") -> Op | None:
    """The 9B takes the words apart, and code checks each field: its words must have been said, a choice needs the words that go with it
    (CHOICES), and the time is read by when.py, not by the model. None when anything does not add up; the act loop then does it on the
    screen. Calls: unclear, engine.complete, when.read, sure."""
    now = now or datetime.now()
    name = unclear(text, front)
    if name is None or engine is None:
        return None
    from .llm.engine import ChatMessage, GenParams

    kind = KINDS_OF[name]
    first = f'{{"{next(iter(kind.ask))}": "'  # the answer is begun for it: a token written costs as much as nine read
    shape = "{" + ", ".join(f'"{f}": "<{what}>"' for f, what in kind.ask.items()) + "}"
    try:
        out = first + await engine.complete([ChatMessage("system", FILL_PROMPT), ChatMessage("user", f'{shape}\nThe user said: "{bare(clean(text))}"')],
                                            GenParams(max_tokens=100, temperature=0.0, timeout_s=8.0, answer_prefix=first))
        got = json.loads(out[: out.index("}") + 1])
    except Exception:  # noqa: BLE001  (no answer in time, or no JSON: the screen way still works)
        return None
    if not isinstance(got, dict) or str(got.get(next(iter(kind.ask)))).strip(" .").lower() == "none":
        return None
    spoken, args = set(re.findall(r"\w+", when.digits(text.lower()))) | set(re.findall(r"\w+", text.lower())), {}
    for f in kind.ask:
        v = str(got.get(f) or "").strip(" .,")
        if not v:
            continue
        if f in CHOICES:
            v = v.lower().replace("_", " ")
            v = v if v in CHOICES[f][1] else next((c for c in CHOICES[f][1] if re.search(rf"\b{c}\b", v)), v)  # "left half" is left
            if v not in CHOICES[f][1] or not re.search(CHOICES[f][1][v], text, re.IGNORECASE):
                return None
        elif not set(re.findall(r"\w+", v.lower())) <= spoken:  # words nobody said
            return None
        args[f] = v
    if "when" in kind.ask:
        said_when = args.pop("when", "")
        w = (when.read(said_when, now) or when.read(f"in {said_when}", now)) if said_when else None  # "30 minutes"
        if said_when and w is None:
            return None
        args["start" if name.startswith("event.") else "due"] = w.iso if w else ""
    op = kind.op(args)
    if op is not None and op.op == "reminder.add":
        op.args.setdefault("due", "")
    return op if op is not None and sure(op, by_model=True) else None
