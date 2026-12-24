"""What the words ask for, before any model runs: an order to do something, or a question?

Doing is the default (route): only a question, a request to explain or draw, a draft, or chat is talked about. When the
words do not settle it, the talk model does, in about 0.3 s. It used to be the other way round, and anything not worded
as a plain order ("No, I want you to...", "Cleck, we're in Chrome. Open a tab for...") was explained instead of done.

An order goes to the act loop (act.py), which really does it. Everything else is answered by the talk model,
which can only talk. Telling them apart by the exact words missed ordinary speech ("Yo Clack open Safari",
"okay search up..."), and the talk model then said "I'm opening Safari now" and nothing happened. So the words
are cleaned first (greetings, fillers, stutters), and what the talk model says is checked too: a reply that
claims an action it cannot take becomes a real one (claims_action, may_be_order; turn.py).

Some orders need no model at all: a web search is a link (web_search), a setting is a pane of System Settings
(first_step), and "open X and ..." starts by opening X.

Calls: re, urllib.parse only.
Needs: nothing from other Clack files.
Used by: actions.TurnActions.plan, act.ActLoop (first_step), turn.py (route, corrected, claims_action), tests, bench/.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote_plus

# ------------------------------------------------------------------ cleaning up speech
_NAME = r"(?:yo ?)?(?:clack|clak|klack|clac|klak|claque|cleck|klek|clack's)"
# "Clack" as speech to text often hears it. Only a name when it is called out ("Clock, ...") or an order follows.
_MISHEARD = re.compile(r"^(?:(?:yo|hey|hi|ok|okay|no|so|and|um)[\s,]+)*(?:clock|quack|black|plaque|clark|cluck|crack|flack|clap|glack|clag|collect|claude|cleo|jack|lack|like)"
                       r"(?:\s*,\s*|\s+(?=(?:can|could|would|will) you\b|i (?:want|need)|we're|we are|please\b|(?:go|open|close|search|look up|turn|play|pause|scroll|go to|type|find"
                       r"|click|show|start|stop|launch|switch|pull up|delete|send|rename|move|make|google|mute|put|get|take)\b))", re.IGNORECASE)
# "click" is that too, but it is also an order of its own: "click play" is a button on the page. The name only when what follows is a
# whole order ("click play some jazz", "click, open Notes").
_CLICK_NAME = re.compile(r"^(?:(?:yo|hey|hi|ok|okay|no|so|and|um)[\s,]+)*click(?:\s*,\s*|\s+(?=(?:can|could|would|will) you\b|(?:please\s+)?(?:go|open|close|search|look up|turn|play|pause|scroll|type|find"
                         r"|show|start|stop|launch|switch|pull up|delete|send|rename|move|make|google|mute|put|get|take)\s+\S+\s+\S))", re.IGNORECASE)
_LEAD = re.compile(
    r"^(?:" + _NAME + r"|yes|yeah|yep|i mean(?: like)?|i meant(?: like)?|i said|you should|you can|go on and|go and|go(?= (?:open|search|turn|click|find|play|close|look|get|to open)\b)|yo|hey|hi|hello|okay|ok|so|alright|all right|um+|uh+|uhm+|er|please|just"
    # These also mean something. "No more notifications" was "more notifications", "right click the file" was "click the file", "like this video" was "this video".
    r"|(?:no|nope|nah|like|right|wait|well|now)(?=\s*[,.!?:;-]|\s+(?:no|yeah|yes|so|please|just|actually|um+|uh+|like|i (?:mean|meant|said|want|need)|(?:can|could|would|will) (?:you|we)|do(?:n[’']?t| not)|let[’']?s|go|open|close|search|look up|turn|play|pause|scroll|type|find|show"
    r"|start|stop|launch|switch|pull up|delete|send|rename|move|make|google|mute|unmute|put|get|take|set|add|remind|write|press|select|choose|quit|minimi[sz]e|archive|copy|save|undo)\b(?!\s+(?:button|tab|key|link|icon|bar)\b)|\s*$)"
    r"|actually|also|then|and|go ahead and|go ahead|try to|try and|let's|lets|let us|i want to|i wanna|i need to"
    r"|(?:can|could|would|will) (?:you|we)|(?:i want|i need|i'd like|i would like|i'd love) you to|help me"
    r"|do me a favou?r and|quickly|real quick|maybe|kindly)\b[\s,.!?:;-]*", re.IGNORECASE)
_FILLER = re.compile(r"(?:,\s*)?\b(?:um+|uh+|uhm+|erm+)\b,?", re.IGNORECASE)
_STUTTER = re.compile(r"\b(\w+(?:\s+\w+)?)(?:[\s,]+\1\b)+", re.IGNORECASE)


_HALF_WORD = re.compile(r"\b([a-z])\s+(?=(?:an?|the)\s+\1[a-z])", re.IGNORECASE)  # "just f a five letter word": the f was taken for a clue


def clean(text: str) -> str:
    """Speech without the greeting, fillers, stutters and politeness: "Yo Clack, um open open my calendar"
    -> "open my calendar". Calls: re. Needs: nothing."""
    t = _FILLER.sub(" ", text or "")
    t = _HALF_WORD.sub("", re.sub(r"\s+", " ", t).strip())
    t = re.sub(r"\b([\w-]+) dot (com|io|org|net|ai|dev|co|app|gg|tv|edu|gov|me|xyz)\b", r"\1.\2", t, flags=re.IGNORECASE)
    t = re.sub(r"\bsearch(?:up|uk|ed up|es up)\s*(?=\w)", "search up ", t, flags=re.IGNORECASE)  # heard as one word
    t = _STUTTER.sub(r"\1", t)
    t = _CLICK_NAME.sub("", _MISHEARD.sub("", t))
    while True:
        s = _LEAD.sub("", t, count=1).lstrip(" ,.!?:;-")
        if s == t or not s:
            break
        t = s
    return _STUTTER.sub(r"\1", t).strip()


# ------------------------------------------------------------------ orders and questions
_QUESTION = re.compile(
    r"^(?:what|what's|whats|why|when|where|where's|who|who's|whose|which|how|how's|is|are|was|were|am|does|do i|do you|do we"
    r"|did|should|shall|may i|can i|could i|has|have|had|explain|describe|tell me|show me|teach me|walk me|talk me"
    r"|summari[sz]e|compare|define|translate|read me|give me|find the|find my|help with)\b", re.IGNORECASE)
# Always an order when a sentence starts with one of these.
_STRONG = (r"open|launch|turn (?:on|off|up|down|it|the|my)|switch (?:on|off|to|the|my)|toggle|enable|disable|click|right[- ]click"
           r"|double[- ]click|tap|navigate to|go to|go on|bring up|pull up|close|quit|play|pause|resume|skip|mute|unmute|scroll|minimi[sz]e"
           r"|maximi[sz]e|un?full ?screen|hide|drag|drop|copy|paste|undo|redo|rename|delete|remove|erase|empty|archive|unsubscribe|send|search"
           r"|google|youtube|download|install|uninstall|upload|attach|export|import|buy|order|book|remind me|bookmark|zoom (?:in|out)"
           r"|log (?:in|out)|sign (?:in|out)|lock|restart|shut down|connect|disconnect|fill (?:in|out)|save|check off|untick|uncheck"
           r"|message|text|call|facetime|email|create|duplicate|sort|crop|rotate|refresh|reload|submit|post|take a screenshot")
# Orders too, unless what follows is about talking ("start by explaining", "add more detail", "select the best option and explain").
_WEAK = (r"start|stop|begin|add|set|make|select|choose|pick|share|move|go back|go forward|go|change|new|mark|pin|star|print|press|hit"
         r"|look up|type|enter|put|increase|decrease|lower|raise|check|tick|use|get|find|clear|reset|replace|insert|schedule|join|leave")
_ORDER = re.compile(rf"^(?:{_STRONG}|{_WEAK})\b", re.IGNORECASE)
_STRONG_RE = re.compile(rf"^(?:{_STRONG})\b", re.IGNORECASE)
_TALKY = re.compile(
    r"\b(?:explain|explaining|explanation|describ\w+|summar\w+|tell me|teach|what|what's|why|which|how|mean|means|meaning|detail|details"
    r"|you said|i said|think|thoughts?|reason|sense|example|sentence|joke|story|understand|diagram|sketch|3d|answer|question|topic"
    r"|to this|to the next (?:step|part|one)|with me|me with|step by step)\b", re.IGNORECASE)
_MAKE_TALK = re.compile(r"^(?:create|make|draw|give) (?:me )?(?:an?|the|another) (?:[\w-]+ ){0,3}?(?:diagram|summary|explanation|sketch|chart|map"
                        r"|model|list|plan|joke|story|poem|example|comparison|table)\b", re.IGNORECASE)
_STOP_TALK = re.compile(r"^(?:stop|quit|pause)(?: it| that| talking| there| now| please)*[\s.!]*$", re.IGNORECASE)
_DRAFT = re.compile(r"^(?:write|draft|reply|respond|answer|type)\b.*\b(?:reply|response|email|message|saying|that says|text)\b|^(?:write|draft|reply|respond)\b",
                    re.IGNORECASE)
# "look up at the top", "go over this", "set up": the verb is not what it seems.
_NOT_REALLY = re.compile(r"^(?:look up at|look up (?:there|here)|go over|go through|go deeper|go on\b(?! \w+\.| youtube| google| the| my| to)|hit me"
                         r"|make sense|make sure i|get it|new to|start over|use this|call it|post[- ]|text (?:is|in|here|on)|order of|email (?:is|in|here)"
                         r"|message (?:is|here)|print means|search (?:is|engine)|play a role|book is|copy that$|check this out)", re.IGNORECASE)


_NEVER_MIND = re.compile(r"(?:^|\b(?:wait|no|actually|oh)[\s,]+)(?:never ?mind|forget (?:it|that|about it)|cancel(?: that| it)?|scratch that)[\s.!]*$|\bnever ?mind[\s.!]*$", re.IGNORECASE)


def called_off(text: str) -> bool:
    """They changed their mind while talking: "open YouTube and search up, wait, never mind." Calls: re."""
    return bool(_NEVER_MIND.search((text or "").strip()))


def is_question(text: str) -> bool:
    """Asks to be told something rather than to have something done. Calls: clean."""
    return bool(_QUESTION.match(clean(text)))


def is_order(text: str) -> bool:
    """True when the words tell Clack to do something in the Mac's apps. A question, a request to explain or
    draw, and a draft ("reply saying...", which is typed for them by the talk model) are not. Calls: clean."""
    t = clean(text)
    if (not t or not _ORDER.match(t) or _QUESTION.match(t) or _STOP_TALK.match(t) or _DRAFT.match(t) or _MAKE_TALK.match(t)
            or _NOT_REALLY.match(t)):
        return False
    if _STRONG_RE.match(t):
        return True
    return not _TALKY.search(t)


_CHAT = re.compile(r"^(?:thanks|thank you|cool|nice|great|good (?:job|morning|night|evening)|well done|wow|haha|lol|that's (?:cool|great|nice|it|right|wrong)|hello|bye|my name is"
                   r"|i (?:love|like|hate) (?:you|it|this)|remember that|forget that|never ?mind)\b", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    """Split speech into sentences, keeping "krillion.io" whole. Calls: re."""
    return [x for x in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if x.strip(" .,!?")]


_LONG = re.compile(r"\b(?:play (?:this|the game|a game|a round|against|wordle|chess|sudoku|a (?:level|puzzle))|solve|win|beat|finish|complete|do (?:the|this|that|it|today's|my|all|these)|fill (?:it )?(?:in|out)|sort|organi[sz]e|tidy|clean up|arrange|compare|figure out|work out|calculate|answer|quiz|puzzle|game|level"
                   r"|every|each|all (?:the|of|my)|one by one|until|make sure|step by step|sign (?:me )?up|register|set up|configure|book|plan)\b", re.IGNORECASE)


# One or two obvious steps: straight to it, without a picture and a plan first. Everything else is thought about.
_SIMPLE = re.compile(r"^(?:open|launch|close|quit|click|double[- ]?click|right[- ]?click|press|tap|scroll|go (?:to|back|forward|home|up|down)|turn|switch|toggle|enable|disable|mute|unmute"
                     r"|play|pause|resume|stop|skip|next|previous|search|look up|google|find|rename|delete|remove|trash|empty|archive|move|drag|copy|paste|cut|undo|redo|save|print|zoom"
                     r"|minimi[sz]e|maximi[sz]e|hide|show|bring|remind|start a (?:new )?(?:note|timer)|(?:make|create|write|add) (?:me )?(?:an? )?(?:new )?(?:note|reminder|folder|tab|window)"
                     r"|new (?:tab|note|window|folder)|add .* to (?:my )?(?:reminders|calendar|notes)|send|email|message|text|call|tick|check|uncheck|select|reload|refresh|full ?screen|tab|get rid)\b", re.IGNORECASE)


# Something found in one place has to end up in another app.
_ELSEWHERE = re.compile(r"\b(?:in|into|to|as) (?:an?|my|the) (?:new )?(?:[\w-]+ )?(?:notes?|e-?mail|reminders?|message|doc|document|spreadsheet|calendar|list)\b", re.IGNORECASE)


def is_long(goal: str) -> bool:
    """Will this take many steps, or need working out how a screen works ("play this", "fill in the form", "sort all of
    these", three things in one go)? Playing music or a video does not. Calls: re."""
    t = goal.strip()
    if re.match(r"^play\b", goal, re.IGNORECASE) and not re.search(r"\b(?:game|level|round|win|beat|puzzle|against|wordle|chess|this)\b", goal, re.IGNORECASE):
        return False
    more = len(_CUT.findall(goal)) + sum(is_order(x) for x in _sentences(goal)[1:])
    if _LONG.search(goal) or len(re.findall(r"\b(?:and|then)\b", goal, re.IGNORECASE)) >= 2 or more >= 2 or more and _ELSEWHERE.search(goal):
        return True
    return not _SIMPLE.match(t)


# What only a picture shows: games and puzzles, drawings, how something looks. Everything else is read as text first.
_EYES = re.compile(r"\b(?:play (?:this|against|a (?:round|level))|games?|puzzles?|mazes?|solve|win|beat|levels?"
                   r"|draw(?:ing)?|paint|sketch|crop|chart|graph|looks? like|colou?r(?:ed|s)?|shapes?|on the (?:map|picture|photo|image|canvas))\b", re.IGNORECASE)


def needs_eyes(goal: str) -> bool:
    """Is this about something a list of controls cannot show? Only then does a task start with a picture (4 s) and a plan (5 s). Calls: re."""
    return bool(_EYES.search(goal))


# "the cheapest blue mug", "one under 20 dollars": nothing on a screen says it, it has to be worked out.
_COMPARES = re.compile(r"\b(?:(?!(?:rest|test|west|east|guest|request|interest|forest|chest|nest|quest|invest|protest|contest|suggest|digest|honest|arrest|harvest|latest|crest|vest|pest|best man)\b)[a-z]{2,}(?:e|i)st|most|least|best|fewest"
                       r"|(?:under|below|over|above|less than|more than|at least|at most|up to|between) (?:\$|€|£)?\d+)\b", re.IGNORECASE)


def compares(goal: str) -> bool:
    """Does a thing have to be picked by comparing? Then one thought comes before the action: clicking at once, the 9B took a wrong one in 5 of 14
    random shops, and in 1 with a thought (2 s). Calls: re."""
    return bool(_COMPARES.search(goal))


_TO_KNOW = re.compile(r"^(?:please )?(?:find (?:me |out|us )|look up\b|check (?:if|whether|when|how|what|which|who|where|the|my|for)\b|see (?:if|whether|when|how|what|which|who)\b|tell me\b|read me\b|track\b|get me the (?:number|time|price|address|name|date)\b|(?:when|where|who|what|which|how (?:much|many|long|far|old))\b)|\b(?:look it up|find (?:that|it) out|find out|check that for me)$", re.IGNORECASE)


def asks_to_know(goal: str) -> bool:
    """Is it done when the answer is told ("look up what the south sold in February")? Then nothing has to be clicked. Calls: re."""
    return bool(_TO_KNOW.search(goal))


def parts(goal: str) -> list[str]:
    """What a goal asks for, one thing each: "search for a recipe, and put the ingredients in a note" -> two. A greeting or a remark
    ("Jazz would be nice, play it") is not one. Calls: split at the next verb (_CUT), _sentences, is_order."""
    out: list[str] = []
    for x in _sentences(goal.partition(_CORRECTS)[0]):
        at = 0
        for m in _CUT.finditer(x):
            if x[at: m.start()].strip():
                out.append(x[at: m.start()])
            at = m.end()
        out.append(x[at:])
    return [p for p in (clean(x).strip(" ,.!?") for x in out) if is_order(p)]


def order_part(text: str) -> str:
    """The sentence that is the order, cleaned, with what follows it: "We're in Chrome right now. I want you to open a
    tab" -> "open a tab". Also after a comma ("I'm on YouTube, search up cats"). "" when none is.
    Calls: is_order, clean."""
    if is_order(text):
        return clean(text)
    parts = _sentences(text)
    for i, x in enumerate(parts):
        if is_order(x):
            return " ".join([clean(x)] + [_HALF_WORD.sub("", y) for y in parts[i + 1:]])
    for x in parts:
        if not _QUESTION.match(clean(x)):
            bits = re.split(r",\s+|\s+so\s+", x)
            for i in range(1, len(bits)):
                if is_order(", ".join(bits[i:])):
                    return clean(", ".join(bits[i:]))
    return ""


def quick_route(text: str) -> str:
    """"do", "talk", or "" when the words alone do not settle it. Calls: order_part, clean."""
    t = clean(text)
    parts = _sentences(text)
    asks = any(_QUESTION.match(clean(x)) for x in parts) or (text or "").rstrip().endswith("?") and not is_order(text)
    if order_part(text) and not any(_QUESTION.match(clean(x)) for x in parts):
        return "do"
    if not t or _CHAT.match(t) or _DRAFT.match(t) or _MAKE_TALK.match(t) or _STOP_TALK.match(t) or (asks and not order_part(text)):
        return "talk"
    return ""


ROUTE_PROMPT = """You sort what a user says to Clack, a helper that can use their Mac for them: open apps and websites, search, click, type, play, scroll, change settings.
Answer with one word.
DO: they want something to happen on the Mac, or say what they want to have, see, watch or get to. Also short wishes ("next video", "Spotify please", "it's too loud").
TALK: they ask something, want something explained or are unsure what it means, tell you about themselves, or just chat.

"I want to watch a video about space" DO
"I don't get what this means" TALK
"we need the calculator" DO
"that was helpful" TALK
"this window is in the way" DO
"I'm not sure what this chart shows" TALK
"my downloads please" DO
"no, the other one" DO
"go for it" DO
"I like short answers" TALK"""


async def route(text: str, engine=None) -> str:
    """Do it, or talk about it? The words when they are clear; otherwise the talk model says (about 0.3 s; the 2B took 0.1 s, but had to be in memory all day for it).
    If it cannot answer in time, anything that is not a question is done. Calls: quick_route, engine.complete."""
    sure = quick_route(text)
    if sure or engine is None:
        return sure or "do"
    from .llm.engine import ChatMessage, GenParams

    try:
        out = await engine.complete([ChatMessage("system", ROUTE_PROMPT), ChatMessage("user", f'"{text.strip()}"')],
                                    GenParams(max_tokens=3, temperature=0.0, timeout_s=2.5))
    except Exception:  # noqa: BLE001  (a timeout, or no model: the user asked for doing over explaining)
        return "do"
    return "talk" if "TALK" in out.upper() else "do"


def may_be_order(text: str) -> bool:
    """Not plainly a question, and it has a verb Clack could act on somewhere: enough to turn a talk reply that
    claims (or refuses) an action into a real one. Calls: clean, is_order."""
    t = clean(text)
    if not t or _QUESTION.match(t) or _DRAFT.match(t) or _STOP_TALK.match(t) or _MAKE_TALK.match(t) or _NOT_REALLY.match(t):
        return False
    return is_order(t) or (bool(re.search(rf"\b(?:{_STRONG})\b", t, re.IGNORECASE)) and not _TALKY.search(t))


# ------------------------------------------------------------------ what a talk reply claims
_DOING = (r"(?:open(?:ing|ed)?|launch(?:ing|ed)?|click(?:ing|ed)?|press(?:ing|ed)?|typ(?:e|ing|ed)|search(?:ing|ed)?|turn(?:ing|ed)? (?:it |that |the [\w-]+ )?(?:on|off)"
          r"|switch(?:ing|ed)?|clos(?:e|ing|ed)|send(?:ing)?|sent|delet(?:e|ing|ed)|play(?:ing|ed)?|scroll(?:ing|ed)?|pull(?:ing|ed)? up|creat(?:e|ing|ed)"
          r"|add(?:ing|ed)?|set(?:ting)? (?:it|a|the|your|up)|navigat(?:e|ing|ed)|tak(?:e|ing) you to)")
_SURE = r"^(?:(?:okay|ok|sure|sure thing|got it|alright|of course|no problem|great|perfect|on it)[,.!]* )*"
_FIRST_PERSON = re.compile(r"\b(?:i'm|i’m|i am|i'll|i’ll|i will|i've|i’ve|i have|i just|let me)\s+(?:(?:now|just|going to|gonna|go ahead and|already|quickly) )*"
                           + _DOING + r"\b", re.IGNORECASE)
_GERUND = re.compile(_SURE + r"(?:now )?(?:opening|launching|clicking|pressing|typing|searching|turning (?:on|off|it)|switching to|closing"
                     r"|sending|deleting|playing|pulling up|creating|adding|navigating|taking you)\b", re.IGNORECASE)
_REFUSES = re.compile(r"\bi (?:can't|can’t|cannot|can not|don't have|don’t have|do not have|am not able|am unable|won't be able)\b|\bi'm (?:not able|unable)\b"
                      r"|\byou'll (?:need|have) to (?:do|open|click|go|turn)\b", re.IGNORECASE)
_DRAWS = re.compile(r"\b(?:diagram|sketch|map|3d|model|draft|picture)\b", re.IGNORECASE)


def claims_action(sentence: str, order: bool = True) -> bool:
    """A sentence of a talk reply that says Clack is doing (or did) something on the Mac. A talk reply cannot, so
    it is never spoken as it is. Drawing a diagram or writing a draft is something it can do.
    order=False (they asked a question): only "I'm opening..." counts; "Opening the valve lets the gas expand" is an
    explanation. Calls: re."""
    said = _FIRST_PERSON.search(sentence) or (order and _GERUND.match(sentence.strip()))
    return bool(said) and not _DRAWS.search(sentence)


def refuses(sentence: str) -> bool:
    """"I can't open apps for you": wrong, the act loop can. Calls: re."""
    return bool(_REFUSES.search(sentence))


# ------------------------------------------------------------------ steps that need no model
SITES = {  # what people call it: (home page, search link)
    "youtube": ("https://www.youtube.com", "https://www.youtube.com/results?search_query="),
    "google": ("https://www.google.com", "https://www.google.com/search?q="),
    "google maps": ("https://www.google.com/maps", "https://www.google.com/maps/search/"),
    "google images": ("https://images.google.com", "https://www.google.com/search?udm=2&q="),
    "wikipedia": ("https://en.wikipedia.org", "https://en.wikipedia.org/w/index.php?search="),
    "amazon": ("https://www.amazon.com", "https://www.amazon.com/s?k="),
    "reddit": ("https://www.reddit.com", "https://www.reddit.com/search/?q="),
    "github": ("https://github.com", "https://github.com/search?q="),
    "twitter": ("https://x.com", "https://x.com/search?q="),
    "netflix": ("https://www.netflix.com", "https://www.netflix.com/search?q="),
    "ebay": ("https://www.ebay.com", "https://www.ebay.com/sch/i.html?_nkw="),
    "linkedin": ("https://www.linkedin.com", "https://www.linkedin.com/search/results/all/?keywords="),
    "stack overflow": ("https://stackoverflow.com", "https://stackoverflow.com/search?q="),
    "gmail": ("https://mail.google.com", "https://mail.google.com/mail/u/0/#search/"),
    "chatgpt": ("https://chatgpt.com", ""), "claude": ("https://claude.ai", ""), "instagram": ("https://www.instagram.com", ""),
    "facebook": ("https://www.facebook.com", ""), "google docs": ("https://docs.google.com", ""), "google drive": ("https://drive.google.com", ""),
}
BROWSERS = {"chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari", "firefox": "Firefox", "arc": "Arc",
            "brave": "Brave Browser", "edge": "Microsoft Edge", "microsoft edge": "Microsoft Edge", "opera": "Opera", "vivaldi": "Vivaldi"}
_SITE_NAMES = "|".join(sorted(map(re.escape, SITES), key=len, reverse=True))
_BROWSER_NAMES = "|".join(sorted(map(re.escape, BROWSERS), key=len, reverse=True))


@dataclass
class First:
    """A first step known from the words: open `target` (in the browser `app`), say `say`; `rest` is what is left
    to do after it, "" when that was all. Calls: nothing."""

    target: str
    say: str
    app: str = ""
    rest: str = ""


# Where a search ends and the next thing to do starts: "Wordle | and do today's", "lofi, | then play the second one".
_NEXT_VERB = (r"click|play|open|tap|select|watch|scroll|pick|choose|press|add|buy|copy|send|read|tell|find|do|solve|beat|win|finish|complete|fill|put|write|make|save|compare"
              r"|download|book|reserve|order|start|take|turn|close|show|go|pause|enter|type|use|sign|log|get|set|give|check|paste|email|text|message|share|see|let|search|look"
              r"|sort|join|try|pull|work|answer|skip|create|note|jot|summari[sz]e|sum|plan|move|rename|delete|print|reply|post|calculate|figure"
              r"|mute|unmute|archive|hide|unhide|empty|restart|switch|remove|drag|duplicate|schedule|remind|increase|change|unsubscribe|cancel|upload|attach|quit|launch|stop|resume|replace|minimi[sz]e")
_CUT = re.compile(rf"(?P<by>\s*,\s*(?:and\s+)?(?:then\s+)?|\s+(?:and\s+)?then\s+|\s+and\s+)(?=(?:{_NEXT_VERB})\b)", re.IGNORECASE)
_ABOUT_HOW = re.compile(r"^(?:how|what|why|where|when|who|which|(?:the )?(?:best|easiest|fastest) ways?|ways?|tips)\b", re.IGNORECASE)  # "how to lose weight and get fit"
_ON_SCREEN = re.compile(r"\b(?:it|this|that|them|these|one|first|second|third|top|links?|results?|videos?|game|me|my|us|today's|note|page|site)\b", re.IGNORECASE)
_RAMBLES = re.compile(r",|\b(?:which|so (?:that|i|we)|already|not here|bro|i mean|up here|right here)\b", re.IGNORECASE)
_ONLY_SAYING = re.compile(r"^(?:know|learn|understand|i'm|i am|it's|it is|that's|that is|this is|there's|there is|because|thanks|thank you|i think|i (?:just )?(?:want|need) to (?:know|learn|understand))\b", re.IGNORECASE)


def split_search(q: str) -> tuple[str, str] | None:
    """The words to search for, and what to do after the search ("" when nothing). None when the words do not say for
    sure where the search ends: then the model reads the whole order, about a second slower. Guessing here is what
    searched Google for "Wordle and do today's Wordle" and called that the whole task. Calls: re."""
    m = _CUT.search(q)
    what, rest = (q[: m.start()], q[m.end():].strip()) if m else (q, "")
    if m and "," not in m.group("by") and "then" not in m.group("by").lower():
        if len(rest.split()) < 2 or _ABOUT_HOW.match(what) and not _ON_SCREEN.search(rest):
            return None  # "plug and play", "how to start and finish a novel"
    if _RAMBLES.search(what) or len(what.split()) > 12:
        return None
    return what, rest


def _later(sentences: list[str]) -> str:
    """What the sentences after a search ask for: "Search up mugs. Then buy the cheapest." Remarks ("It's a word game.",
    "I want to know more about it.") are not work. Calls: clean."""
    return " ".join(x for x in sentences if clean(x) and not _ONLY_SAYING.match(clean(x)))
# "google" and "youtube" are verbs only at the start or after "and": in "how LLMs work on YouTube and play the first
# one" YouTube is the place.
_SEARCH = re.compile(r"(?:\b(?:search(?: up| for| google for| the web for| online for)?|look up)|(?:^|\b(?:and|then) )(?:google|youtube))\s+(?!up\b|for\b)(?P<q>.+)$", re.IGNORECASE)
_SEARCH_AGAIN = re.compile(r"\b(?:search up|search for|look up)\s+(?P<q>.+)$", re.IGNORECASE)


def web_search(text: str, window: str = "") -> First | None:
    """A search on the web as a link: "search up how LLMs work on YouTube", "open Chrome and google flights to
    Rome". On a site already (the window title says so) a plain "search for ..." means that site. None for a search
    inside an app ("search my notes for milk"), or anything else. Calls: clean, urllib.parse.quote_plus.
    """
    parts = _sentences(text)
    t = clean(parts[0] if parts else "").rstrip(" .!?")  # not the next sentence: "Search up LLMs. I want to know more."
    later = _later(parts[1:])
    video = _VIDEO.match(t)
    if video:
        t = f"search for {video.group('q')} on youtube"
    tab = _TAB_FOR.match(t)
    if tab:
        t = "search for " + tab.group("q")
        window = ""  # a new tab is not a search on the site that is open
    if not re.match(rf"^(?:search|look up|google|youtube|(?:open|launch|go to|go on|pull up|switch to|use)\s+(?:up )?(?:{_BROWSER_NAMES}|{_SITE_NAMES})\b.*\b(?:search|look up|google))\b",
                    t, re.IGNORECASE):
        return None
    m = _SEARCH.search(t)
    while m is not None:  # "search up since we're on YouTube search up how LLMs work": the last one has the words
        inner = _SEARCH_AGAIN.search(m.group("q"))
        if inner is None:
            break
        m = inner
    if m is None:
        return None
    cut = split_search(m.group("q"))
    if cut is None:
        return None
    q, rest = cut[0], " ".join(x for x in (cut[1], later) if x)
    low = t.lower()
    browser = next((BROWSERS[b] for b in sorted(BROWSERS, key=len, reverse=True) if re.search(rf"\b(?:open|launch|in|on|using|with|use|to|up) {re.escape(b)}\b", low)), "")
    if re.match(r"^search google for\b", low):
        window = ""
    site = next((s for s in sorted(SITES, key=len, reverse=True) if re.search(rf"\b(?:on|in|to|open|up|from|at|launch) {re.escape(s)}\b", low)), "")
    if not site and re.match(r"^youtube\s", low):
        site = "youtube"
    q = re.sub(rf"\b(?:on|in|using|with|from|at) (?:the )?(?:{_SITE_NAMES}|{_BROWSER_NAMES}|web|internet)\b", " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\b(?:for me|please|right now)\b", " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip(" ,.!?")
    if not q or re.search(r"\b(?:in|inside|through) (?:my |the |this )?[A-Za-z]+(?: app)?$", q) and not site or re.match(r"^(?:my|this|the page|the document|in)\b", q, re.IGNORECASE):
        return None
    if _DOMAIN.match(q) and not _FILE.search(q):  # "search up krillion.io": they want that website, wherever they are now
        return First("https://" + q.lower(), f"Opening {q.lower()}.", browser, rest)
    if q.lower() in SITES:  # "open Chrome and search up YouTube": they want the site
        return First(SITES[q.lower()][0], f"Opening {_name(q)}.", browser, rest)
    if not site:
        site = next((s for s in ("youtube", "amazon", "reddit", "github", "wikipedia", "ebay") if s in window.lower()), "google")
    link = SITES[site][1]
    if not link:
        return None
    return First(link + quote_plus(q), f"Searching {_name(site)} for {q}.", browser, rest)


_DOMAIN = re.compile(r"^(?:[\w-]+\.)+[a-z]{2,12}$", re.IGNORECASE)
_TAB_FOR = re.compile(r"^(?:open|make|start|get|create)\s+(?:me )?(?:up )?(?:an?|another)\s+(?:new |different |separate )?tab\s+(?:for|to|with|on|and (?:go to|search(?: up| for)?|look up))\s+(?P<q>.+)$", re.IGNORECASE)
_VIDEO = re.compile(r"^(?:watch|see|find|play|pull up|put on|look for|search(?: up| for)?|get|show)\s+(?:me )?(?:an?|some|the)?\s*(?:youtube )?(?:videos?|tutorials?)\s+(?:about|on|of|for|explaining)\s+(?P<q>.+?)(?:\s+on youtube)?$", re.IGNORECASE)
_NOT_THERE = re.compile(r"\bnot (?:on |in |from )?(?:the )?(?P<site>" + _SITE_NAMES + r")\b", re.IGNORECASE)


def corrected(text: str, before: str) -> str:
    """The goal when they correct what was just done: "No, not YouTube, the actual game" after "search up Krillion the
    game" is that search again, on Google. Other corrections keep both, so the act loop knows what "the other one"
    means. "" when this is not a correction. Calls: web_search."""
    if not before or not re.match(r"^\W*(?:(?:yo|hey)\s+)?(?:\w+,\s+)?(?:no|nope|not|wrong|i mean|i meant|i said|the other)\b", text, re.IGNORECASE):
        return ""
    off = _NOT_THERE.search(text)
    was = web_search(before, window="")
    if off and was is not None and not order_part(text):
        q = re.sub(rf"\b(?:on|in) (?:{_SITE_NAMES})\b", "", was.say.split(" for ", 1)[-1] if " for " in was.say else "", flags=re.IGNORECASE).strip(" .")
        if q:
            return f"search google for {q}"
    return f"{order_part(text) or clean(text)} (this corrects the last thing they asked: {before})"


def _name(site: str) -> str:
    """"youtube" -> "YouTube". Calls: nothing."""
    return {"youtube": "YouTube", "github": "GitHub", "ebay": "eBay", "linkedin": "LinkedIn", "chatgpt": "ChatGPT", "gmail": "Gmail"}.get(site.lower(), site.title())


_SETTINGS = [  # words in an order about a setting -> its pane
    (r"dark mode|light mode|appearance|accent colou?r", "Appearance"), (r"blue ?tooth", "Bluetooth"), (r"wi-?fi|wireless", "Wi-Fi"),
    (r"night shift|true tone|resolution|screen brightness", "Displays"), (r"do not disturb|focus mode", "Focus"), (r"sound output|sound input|alert sound|alert volume", "Sound"),
    (r"low power mode", "Battery"), (r"wallpaper", "Wallpaper"), (r"notifications? (?:for|from)|notification settings", "Notifications"),
    (r"key repeat|keyboard shortcut|keyboard brightness", "Keyboard"), (r"tracking speed|natural scrolling|tap to click", "Trackpad"),
    (r"stage manager|hot corners|(?:the )?dock(?: size)?$|hide the dock", "Desktop & Dock"), (r"airdrop|airplay", "General"),
]
_SETTING_VERB = re.compile(r"^(?:turn|switch|toggle|enable|disable|set|change|increase|decrease|make|hide|show|connect|disconnect|use|activate|deactivate)\b", re.IGNORECASE)
_OPEN_THEN = re.compile(r"^(?:open|launch|go to|go on|switch to|pull up|bring up)\s+(?:up\s+)?(?:the |my )?(?P<app>[\w.&'+-]+(?: [\w.&'+-]+){0,2}?)(?: app)?"
                        r"(?:\s*,\s*(?:and |then )*|\s+(?:and then|and|then)\s+)(?P<rest>.+)$", re.IGNORECASE)
_GO_TO = re.compile(r"^(?:go to|open|visit|pull up|bring up|navigate to|take me to)\s+(?:up\s+)?(?P<site>(?:https?://)?(?:[\w-]+\.)+[a-z]{2,12}(?:/\S*)?)"
                    rf"(?:\s+(?:in|on|with)\s+(?P<app>{_BROWSER_NAMES}))?(?:\s*,?\s+(?:and then|and|then)\s+(?P<rest>.+))?$", re.IGNORECASE)
_FILE = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|png|jpe?g|gif|heic|mov|mp[34]|zip|dmg|pkg|app|pages|numbers|key|py|js|ts|html?|json|swift)$", re.IGNORECASE)
_VAGUE = {"it", "this", "that", "them", "one", "file", "folder", "link", "menu", "tab", "window", "page", "a", "an", "the", "new", "first", "last", "next", "top", "second"}


_CORRECTS = " (this corrects the last thing they asked: "


def first_step(text: str, window: str = "") -> First | None:
    """The first thing to open for an order, when the words alone say it: a web search, a setting's own pane, or the
    app in "open X and ...". None: the model picks. A correction of a longer order ("No, I meant search up Wordle"
    after "search up Wordle and play it") still has the rest of that order to do. Calls: _first_step, is_long."""
    now, _, before = text.partition(_CORRECTS)
    f = _first_step(now, window)
    if f is not None and before and not f.rest:
        was = _first_step(before, window)
        if was.rest if was is not None else is_long(before):
            f.rest = f"the rest of: {before.rstrip(')')}"
    return f


def _first_step(text: str, window: str = "") -> First | None:
    """first_step for one order. Calls: web_search, clean."""
    w = web_search(text, window)
    if w is not None:
        return w
    t = clean(text).rstrip(" .!?")
    m = _GO_TO.match(t)
    if m and not _FILE.search(m.group("site")):
        site = m.group("site")
        return First("https://" + site if "://" not in site else site, f"Opening {site}.", BROWSERS.get((m.group("app") or "").lower(), ""), m.group("rest") or "")
    m = re.match(rf"^(?:open|go to|go on|pull up|bring up|launch) (?:up )?(?P<s>{_SITE_NAMES})(?: (?:in|on|with) (?P<b>{_BROWSER_NAMES}))?$", t, re.IGNORECASE)
    if m and m.group("s").lower() not in ("claude", "chatgpt"):
        return First(SITES[m.group("s").lower()][0], f"Opening {_name(m.group('s'))}.", BROWSERS.get((m.group("b") or "").lower(), ""))
    if re.match(r"^remind me\b", t, re.IGNORECASE) or re.search(r"\b(?:my|to|in|on|off|from) (?:my |the )?reminders\b", t, re.IGNORECASE):
        return First("Reminders", "Opening Reminders.", rest=t)
    if re.match(r"^(?:start|make|create|take|write|new|add|jot down)\s+(?:me )?(?:an? )?(?:new |quick )?note\b", t, re.IGNORECASE):
        return First("Notes", "Opening Notes.", rest=t)
    m = re.match(r"^play\s+.+\s+(?:on|in|with)\s+(?P<app>spotify|music|apple music|podcasts)$", t, re.IGNORECASE)
    if m:
        return First(m.group("app"), f"Opening {m.group('app').title()}.", rest=t)
    if _SETTING_VERB.match(t):
        for words, pane in _SETTINGS:
            if re.search(rf"\b(?:{words})\b", t, re.IGNORECASE):
                return First(f"{pane} settings", f"Opening {pane} settings.", rest=t)
    m = _OPEN_THEN.match(t)
    if m:
        app, rest = m.group("app").strip(), m.group("rest")
        if not (set(app.lower().split()) & _VAGUE):
            if app.lower() in SITES and app.lower() not in ("claude", "chatgpt"):
                return First(SITES[app.lower()][0], f"Opening {_name(app)}.", rest=rest)
            return First(app, f"Opening {app[0].upper() + app[1:]}.", rest=rest)
    return None
