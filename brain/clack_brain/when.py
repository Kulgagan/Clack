"""Times as people say them, without a model: "tomorrow at half past four", "in an hour and a quarter", "on the 15th".

take() cuts such words off the start or the end of a phrase and leaves the rest ("call mom" out of "call mom tomorrow at 9").
Words in the middle stay where they are: in "read the Friday report" Friday is not a time.

An hour without am or pm is the next one that makes sense: at 14:20, "at 6" is six in the evening and "at 9" nine in the evening; tomorrow
"at 9" is the morning and "at 5" the afternoon. Parts of the day have an hour (PARTS).

Calls: re, datetime. Needs: nothing from other Clack files. Used by: direct.py, tests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
PARTS = {"morning": 9, "noon": 12, "midday": 12, "lunchtime": 12, "lunch": 12, "afternoon": 15, "evening": 18, "night": 20, "tonight": 20, "midnight": 0}
_ONES = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ORDINALS = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 1)} | {"thirtieth": 30}


@dataclass(frozen=True)
class When:
    """A moment, or a day without a time (timed False). end: "from 3 to 4". Calls: nothing."""

    at: datetime
    timed: bool = True
    end: datetime | None = None

    @property
    def iso(self) -> str:
        """"2027-03-09T18:00", or "2027-03-15" for a whole day, as the protocol carries it. Calls: nothing."""
        return self.at.strftime("%Y-%m-%dT%H:%M") if self.timed else self.at.strftime("%Y-%m-%d")


def digits(text: str) -> str:
    """Number words as digits: "twenty five minutes" -> "25 minutes", "nine and a half minutes" -> "9.5 minutes". "a" and "one" stay
    words where they are no number ("a call", "the red one"). Calls: re."""
    def tens(m: re.Match) -> str:
        return str(_TENS[m.group(1).lower()] + (_ONES[m.group(2).lower()] if m.group(2) else 0))

    def nth(n: int) -> str:
        return f"{n}{'th' if 10 < n < 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

    ones = "|".join(w for w in _ONES if w not in ("zero", "one"))
    # A date said in words. Left to the rules below, "the twenty first of May" was "20 first of May": today at 20:00.
    nths, months = "|".join(_ORDINALS), "|".join(MONTHS)
    t = re.sub(rf"\b(twenty|thirty)[ -]({'|'.join(list(_ORDINALS)[:9])})\b", lambda m: nth(_TENS[m.group(1).lower()] + _ORDINALS[m.group(2).lower()]), text, flags=re.IGNORECASE)
    t = re.sub(rf"\b({nths})(?= of (?:{months})\b)|(?<=\b)(?P<m>(?:{months}) (?:the )?)(?P<n>{nths})\b", lambda m: (m.group("m") or "") + nth(_ORDINALS[(m.group("n") or m.group(1)).lower()]), t, flags=re.IGNORECASE)
    t = re.sub(rf"\b({'|'.join(_TENS)})(?:[ -]({'|'.join(list(_ONES)[1:10])}))?\b", tens, t, flags=re.IGNORECASE)
    t = re.sub(rf"\b({ones})\b", lambda m: str(_ONES[m.group(1).lower()]), t, flags=re.IGNORECASE)
    t = re.sub(r"\bone(?= (?:hour|minute|second|day|week|percent|o'?clock|am|pm|thirty|fifteen)\b)", "1", t, flags=re.IGNORECASE)
    t = re.sub(r"(?<=\bat )one\b", "1", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(\d+) and a half\b", r"\1.5", t, flags=re.IGNORECASE)
    return re.sub(r"\b(\d+) and a quarter\b", r"\1.25", t, flags=re.IGNORECASE)


# ------------------------------------------------------------------ the pieces a time is said in
_NUM = r"\d+(?:\.\d+)?"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?)"
_LENGTH = (rf"(?:half an hour|half a minute|an? hour and (?:a half|a quarter|{_NUM} minutes?)|an? quarter of an hour|a couple (?:of )?(?:minutes|hours|days|weeks)"
           rf"|(?:{_NUM}|an?) (?:more )?{_UNIT}(?:(?:,? and|,)? {_NUM} {_UNIT})?)")
_CLOCK = (r"(?:(?:half past|quarter past|quarter to|\d{1,2} (?:minutes )?(?:past|to)) \d{1,2}|\d{1,2}[:.]\d{2}|\d{1,2} o'?clock|\d{1,2}(?! ?(?:sec|min|hour|hr|day|week|month|percent|%)))"
          r"(?: ?(?:a\.?m\.?|p\.?m\.?)(?![a-z]))?(?: (?:in the (?:morning|afternoon|evening)|at night))?")
_DAY = (rf"(?:the day after tomorrow|tomorrow|tmrw|today|(?:this coming |this |next |coming )?(?:{'|'.join(DAYS)})(?: week)?|next week|next month|(?:the |this |next )?weekend"
        rf"|(?:the )?\d{{1,2}}(?:st|nd|rd|th)(?: of)?(?: (?:{'|'.join(MONTHS)}))?|(?:{'|'.join(MONTHS)}) (?:the )?\d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}} (?:{'|'.join(MONTHS)})"
        rf"|the (?:{'|'.join(_ORDINALS)}))(?: (?:morning|afternoon|evening|night))?")
_PART = r"(?:tonight|(?:this |in the )(?:morning|afternoon|evening)|at night|(?:at |around )?(?:noon|midday|midnight|lunchtime)|at lunch)"
_RANGE = rf"(?:from |between )?{_CLOCK} ?(?:to|until|till|and|-|–) ?{_CLOCK}"
_ATOM = rf"(?:in {_LENGTH}(?: from now)?|for {_LENGTH}(?= to\b)|{_LENGTH} from now|(?:from |between ){_CLOCK} (?:to|until|till|and) {_CLOCK}|(?:at|by|around) {_CLOCK}|(?:for )?(?:{_CLOCK}(?<=[ap]m)|{_CLOCK}(?<=[ap]\.m\.)|\d{{1,2}}:\d{{2}}|\d{{1,2}} o'?clock)|(?:half|quarter) (?:past|to) \d{{1,2}}|(?:on |for |by )?{_DAY}|(?:for )?{_PART})"
_WHEN = rf"(?:{_ATOM})(?:,? (?:{_ATOM}))*"
_START = re.compile(rf"^(?:{_WHEN})(?=$|[\s,.:;!?])", re.IGNORECASE)
_END = re.compile(rf"(?:^|(?<=[\s,]))(?:{_WHEN})$", re.IGNORECASE)
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def seconds(text: str) -> float | None:
    """How long "12 minutes", "an hour and a quarter" or "1 hour 30 minutes" is. None when there is no length in it. Calls: digits."""
    t = digits(text.lower())
    m = re.search(_LENGTH, t)
    if not m:
        return None
    s = m.group(0)
    fixed = {"half an hour": 1800, "half a minute": 30, "quarter of an hour": 900}
    for k, v in fixed.items():
        if s.endswith(k):
            return v
    if "couple" in s:
        return 2 * _SECONDS[re.search(r"(minutes|hours|days|weeks)", s).group(1)[0]]
    total = 0.0
    for n, unit in re.findall(rf"({_NUM}|\ban?\b) (?:more )?({_UNIT})", s):
        total += (1.0 if n.startswith("a") else float(n)) * (30 * 86400 if unit.startswith("month") else _SECONDS[unit[0]])
    return total + (1800 if "and a half" in s else 900 if "and a quarter" in s else 0)


def _clock(s: str, day: date, now: datetime, part: str) -> datetime:
    """An hour as said, on a day. Calls: nothing. Needs: `part`, the part of the day said with it, or ""."""
    s = s.lower()
    m = re.search(r"(half|quarter|\d{1,2})(?: minutes)? (past|to) (\d{1,2})", s)
    if m:
        off = {"half": 30, "quarter": 15}.get(m.group(1)) or int(m.group(1))
        h, mi = (int(m.group(3)), off) if m.group(2) == "past" else (int(m.group(3)) - 1, 60 - off)
        h = 12 if h == 0 else h
    else:
        m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?", s)
        h, mi = int(m.group(1)), int(m.group(2) or 0)
    if re.search(r"p\.?m\b|afternoon|evening|at night", s) or part in ("afternoon", "evening", "tonight", "night") and not re.search(r"a\.?m\b", s):
        h = h % 12 + 12 if h <= 12 else h
    elif re.search(r"a\.?m\b|morning", s) or part == "morning":
        h = h % 12 if h == 12 else h
    elif h <= 12:  # not said: the next one that makes sense
        if day == now.date():
            for guess in ((h % 12, h % 12 + 12) if h != 12 else (12, 24)):
                if guess < 24 and datetime.combine(day, time(guess, mi)) > now and not (guess < 7):
                    return datetime.combine(day, time(guess, mi))
            h = h % 12 + 12 if h % 12 + 12 < 24 else h
        elif h < 7:
            h += 12
    if h >= 24 or mi >= 60:
        raise ValueError(s)
    return datetime.combine(day, time(h, mi))


def _day(s: str, now: datetime) -> date:
    """The day some words name. A weekday is the next one; "next Friday" the one in the week after this. Calls: nothing."""
    s, today = s.lower(), now.date()
    if "day after tomorrow" in s:
        return today + timedelta(2)
    if "tomorrow" in s or "tmrw" in s:
        return today + timedelta(1)
    if "next week" in s and not any(d in s for d in DAYS):
        return today + timedelta(7 - today.weekday())
    if "next month" in s:
        return (today.replace(day=1) + timedelta(32)).replace(day=1)
    if "weekend" in s:
        return today + timedelta((5 - today.weekday()) % 7)
    for n, d in enumerate(DAYS):
        if d in s:
            ahead = (n - today.weekday()) % 7 or 7
            if "next" in s and ahead < 7 - today.weekday():  # still this week: they mean the one after
                ahead += 7
            return today + timedelta(ahead)
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", s)
    month = next((n for n, x in enumerate(MONTHS, 1) if x in s), 0)
    number = int(m.group(1)) if m else next((v for k, v in _ORDINALS.items() if re.search(rf"\b{k}\b", s)), 0)
    if number:
        for k in range(13):
            y, m0 = divmod(today.month - 1 + k, 12)
            if month and m0 + 1 != month:
                continue
            try:
                d = date(today.year + y, m0 + 1, number)
            except ValueError:
                continue
            if d >= today:
                return d
        raise ValueError(s)
    return today


def read(words: str, now: datetime) -> When | None:
    """What a run of time words means, None when they name no real time (the 31st of February). Calls: _clock, _day, seconds."""
    t = digits(words.lower().replace("’", "'")).strip(" ,.")
    try:
        m = re.search(rf"\b(?:in|^for) ({_LENGTH})|({_LENGTH}) from now", t)  # "a reminder for twenty minutes to check the oven": it was put at 20:00
        if m:
            s = seconds(m.group(1) or m.group(2))
            if s is None:
                return None
            if s >= 86400 and s % 86400 == 0:  # "in three days": that day, at the hour said with it, if any
                day = now.date() + timedelta(seconds=s)
                rest = (t[: m.start()] + t[m.end():]).strip(" ,")
                c = re.search(rf"(?:at|by|around) ({_CLOCK})", rest)
                return When(_clock(c.group(1), day, now, "")) if c else When(datetime.combine(day, time()), timed=False)
            at = now + timedelta(seconds=s)
            return When(at if s < 60 else at.replace(second=0, microsecond=0))
        part = next((p for p in ("tonight", "morning", "afternoon", "evening", "midnight", "midday", "noon", "lunchtime", "lunch", "night") if re.search(rf"\b{p}\b", t)), "")
        said = re.search(rf"(?:^|\b(?:on|for|by) |(?<=[\s,]))({_DAY.removesuffix('(?: (?:morning|afternoon|evening|night))?')})(?=$|[\s,])", t)
        day = _day(said.group(1), now) if said else now.date()
        rest = t[: said.start()] + " " + t[said.end():] if said else t
        r = re.search(rf"(?:from |between )({_CLOCK}) (?:to|until|till|and) ({_CLOCK})", rest)
        if r:
            b = _clock(r.group(2), day, now, part)
            a = _clock(r.group(1), day, now, part)
            if a >= b and a - timedelta(hours=12) < b and a.hour >= 12:
                a -= timedelta(hours=12)  # "from 11 to 1"
            if b <= a:
                b += timedelta(hours=12)
            return When(a, end=b)
        c = re.search(rf"(?:\b(?:at|by|around|for) )({_CLOCK})|({_CLOCK})", rest)
        if c:
            at = _clock(c.group(1) or c.group(2), day, now, part)
            if not said and not part and at <= now:  # "at 1 pm" said at two: tomorrow
                at += timedelta(1)
            return When(at)
        if part:
            at = datetime.combine(day + timedelta(part == "midnight"), time(PARTS[part]))
            if not said and at <= now and part != "tonight":
                at += timedelta(1)  # "in the morning", said in the afternoon
            return When(at)
        return When(datetime.combine(day, time()), timed=False) if said else None
    except (ValueError, OverflowError):
        return None


def take(text: str, now: datetime) -> tuple[When | None, str]:
    """The time at the start or the end of a phrase, and the phrase without it. (None, text) when there is none.
    Calls: digits, read."""
    t = digits(re.sub(r"\s+", " ", text.replace("’", "'"))).strip(" ,.!?")
    for rx in (_END, _START):
        m = rx.search(t)
        if m is None:
            continue
        w = read(m.group(0), now)
        if w is None:
            continue
        rest = (t[: m.start()] + t[m.end():]).strip(" ,.:;!?")
        other = (_START if rx is _END else _END).search(rest)  # "tomorrow ... at 9": one time in two places
        if other is not None and other.group(0) != rest:
            both = read(f"{other.group(0)} {m.group(0)}", now)
            if both is not None:
                return both, (rest[: other.start()] + rest[other.end():]).strip(" ,.:;!?")
        return w, rest
    return None, t


def spoken(iso: str, now: datetime) -> str:
    """A time as it is said back: "today at 6 pm", "on Monday 15 March". Calls: nothing."""
    if not iso:
        return ""
    timed = "T" in iso
    d = datetime.fromisoformat(iso)
    ahead = (d.date() - now.date()).days
    day = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(ahead) or f"on {d.strftime('%A')}" + ("" if 0 < ahead < 7 else f" {d.day} {d.strftime('%B')}")
    if not timed:
        return day
    clock = f"{d.hour % 12 or 12}{f':{d.minute:02d}' if d.minute else ''} {'am' if d.hour < 12 else 'pm'}"
    return f"{day} at {clock}"
