"""What the words ask for, before any model runs: an order to do something, or a question?

An order goes to the act loop (act.py), which really does it. Everything else is answered by the talk model,
which can only talk. Telling them apart by the exact words missed ordinary speech ("Yo Clack open Safari",
"okay search up..."), and the talk model then said "I'm opening Safari now" and nothing happened. So the words
are cleaned first (greetings, fillers, stutters), and what the talk model says is checked too: a reply that
claims an action it cannot take becomes a real one (claims_action, may_be_order; turn.py).

Some orders need no model at all: a web search is a link (web_search), a setting is a pane of System Settings
(first_step), and "open X and ..." starts by opening X.

Calls: re, urllib.parse only.
Needs: nothing from other Clack files.
Used by: actions.TurnActions.plan, act.ActLoop (first_step), turn.py (claims_action, may_be_order), tests, bench/.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote_plus

# ------------------------------------------------------------------ cleaning up speech
_NAME = r"(?:yo ?)?(?:clack|clak|klack|clac|klak|claque)"
_LEAD = re.compile(
    r"^(?:" + _NAME + r"|yo|hey|hi|hello|okay|ok|so|well|alright|all right|right|um+|uh+|uhm+|er|like|please|just|now"
    r"|actually|also|then|and|wait|go ahead and|go ahead|try to|try and|let's|lets|let us|i want to|i wanna|i need to"
    r"|(?:can|could|would|will) (?:you|we)|(?:i want|i need|i'd like|i would like|i'd love) you to|help me"
    r"|do me a favou?r and|quickly|real quick|maybe|kindly)\b[\s,.!?:;-]*", re.IGNORECASE)
_FILLER = re.compile(r"(?:,\s*)?\b(?:um+|uh+|uhm+|erm+)\b,?", re.IGNORECASE)
_STUTTER = re.compile(r"\b(\w+(?:\s+\w+)?)(?:[\s,]+\1\b)+", re.IGNORECASE)


def clean(text: str) -> str:
    """Speech without the greeting, fillers, stutters and politeness: "Yo Clack, um open open my calendar"
    -> "open my calendar". Calls: re. Needs: nothing."""
    t = _FILLER.sub(" ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    t = _STUTTER.sub(r"\1", t)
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


_THEN = re.compile(r"[\s,]+(?:and|then|and then)\s+(?=(?:click|play|open|tap|select|watch|scroll|pick|choose|press|add|buy|copy|send|read|tell|find)\b)", re.IGNORECASE)
# "google" and "youtube" are verbs only at the start or after "and": in "how LLMs work on YouTube and play the first
# one" YouTube is the place.
_SEARCH = re.compile(r"(?:\b(?:search(?: up| for| the web for| online for)?|look up)|(?:^|\b(?:and|then) )(?:google|youtube))\s+(?!up\b|for\b)(?P<q>.+)$", re.IGNORECASE)
_SEARCH_AGAIN = re.compile(r"\b(?:search up|search for|look up)\s+(?P<q>.+)$", re.IGNORECASE)


def web_search(text: str, window: str = "") -> First | None:
    """A search on the web as a link: "search up how LLMs work on YouTube", "open Chrome and google flights to
    Rome". On a site already (the window title says so) a plain "search for ..." means that site. None for a search
    inside an app ("search my notes for milk"), or anything else. Calls: clean, urllib.parse.quote_plus.
    """
    t = clean(text).rstrip(" .!?")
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
    q, rest = m.group("q"), ""
    parts = _THEN.split(q, maxsplit=1)
    if len(parts) == 2:
        q, rest = parts
    low = t.lower()
    browser = next((BROWSERS[b] for b in sorted(BROWSERS, key=len, reverse=True) if re.search(rf"\b(?:open|launch|in|on|using|with|use|to|up) {re.escape(b)}\b", low)), "")
    site = next((s for s in sorted(SITES, key=len, reverse=True) if re.search(rf"\b(?:on|in|to|open|up|from|at|launch) {re.escape(s)}\b", low)), "")
    if not site and re.match(r"^youtube\s", low):
        site = "youtube"
    q = re.sub(rf"\b(?:on|in|using|with|from|at) (?:the )?(?:{_SITE_NAMES}|{_BROWSER_NAMES}|web|internet)\b", " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\b(?:for me|please|right now)\b", " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip(" ,.!?")
    if not q or re.search(r"\b(?:in|inside|through) (?:my |the |this )?[A-Za-z]+(?: app)?$", q) and not site or re.match(r"^(?:my|this|the page|the document|in)\b", q, re.IGNORECASE):
        return None
    if q.lower() in SITES:  # "open Chrome and search up YouTube": they want the site
        return First(SITES[q.lower()][0], f"Opening {_name(q)}.", browser, rest)
    if not site:
        site = next((s for s in ("youtube", "amazon", "reddit", "github", "wikipedia", "ebay") if s in window.lower()), "google")
    link = SITES[site][1]
    if not link:
        return None
    return First(link + quote_plus(q), f"Searching {_name(site)} for {q}.", browser, rest)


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


def first_step(text: str, window: str = "") -> First | None:
    """The first thing to open for an order, when the words alone say it: a web search, a setting's own pane, or the
    app in "open X and ...". None: the model picks. Calls: web_search, clean."""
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
