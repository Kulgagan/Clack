"""Words that fit a pattern, for [WORDS:...] in the act loop: crosswords, hangman, anagrams, word games, a half-read word.

A small model knows what a clue means but is poor at thinking of a word that fits it: spelling is not how it sees words.
Looking one up is quick and exact. It knows nothing about any game: the model reads the clues and writes the pattern.

Calls: dictation/data/en_common_words.txt (most common first), /usr/share/dict/words (what is a real word; part of macOS).
Guesses keeps the tries at a word, for games: without it the 9B entered the same wrong word three times (bench/long_eval.py, wordle: 4 of 4 with it).
Needs: nothing else. Used by: act.ActLoop, tests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .dictation.vocab import DATA

DICT = Path("/usr/share/dict/words")
SHOWN = 12
HOW = "One clue after the other: [WORDS:<how many> letters; <letter> at <place>; <letter> not at <place>; has <letters in it somewhere>; no <letters ruled out>]. Leave out what you do not know."


@lru_cache(maxsize=1)
def _all() -> list[str]:
    """Real words, the most common first. Calls: nothing. Needs: the word files (without the macOS one: the common ones as they are)."""
    try:
        common = [w for w in DATA.read_text().split() if w.isascii() and w.isalpha()]
    except OSError:
        return []
    try:
        real = {w for w in DICT.read_text().split() if w.islower()}
    except OSError:
        return common

    def known(w: str) -> bool:
        """In the dictionary, which leaves out plurals and verb endings. Calls: nothing."""
        return w in real or any(w.endswith(e) and w[: -len(e)] + add in real for e, add in (("s", ""), ("es", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"), ("ies", "y")))

    return [w for w in common if known(w)]


def look_up(arg: str, tried: list[str] = ()) -> str:  # type: ignore[assignment]
    """The words that fit, most common first, as a line for the model. `tried`: left out. Calls: _all."""
    pattern, length, has, no, away, at = "", 0, [], set(), [], {}
    for part in re.split(r"[;,|]\s*(?=\S{3,}|\w\s+(?:not|at|is|in)\b)|;", arg.lower()):
        part = part.strip(" .;,")
        spot = re.match(r"^([a-z])\s+(?:is\s+)?not\s+(?:at |in |place |position )*((?:\d[\s,and]*)+)$", part)
        put = re.match(r"^([a-z])\s+(?:is\s+)?(?:at|in)\s+(?:place |position )*((?:\d[\s,and]*)+)$", part)
        lead = re.match(r"^(has|have|with|contains?|includes?|not|no|without|excludes?)\b[\s:]*(.*)$", part)
        size = re.match(r"^(\d+)[\s-]*(?:letters?)?$", part)
        if spot:
            away += [(spot.group(1), int(d)) for d in re.findall(r"\d", spot.group(2))]
        elif put:
            at.update({int(d): put.group(1) for d in re.findall(r"\d", put.group(2))})
        elif lead:
            letters = re.findall(r"[a-z]", re.sub(r"\band\b|\bletters?\b", " ", lead.group(2)))
            if lead.group(1)[0] in "hwci" and lead.group(1) != "without":
                has += letters
            else:
                no |= set(letters)
        elif size:
            length = int(size.group(1))
        elif re.fullmatch(r"[a-z]", part):
            has.append(part)
        elif re.fullmatch(r"[a-z]{4,}", part) and part in tried:
            return f"{part} was tried already. Write what its answer said. " + HOW
        elif re.fullmatch(r"[a-z?_.*\s-]+", part) and re.search(r"[?_.*-]", part):
            pattern = re.sub(r"[_.*-]", "?", part.replace(" ", ""))
    if at and not pattern:
        pattern = "".join(at.get(i, "?") for i in range(1, (length or max([len(t) for t in tried[-1:]] + [max(at)])) + 1))
    length = length or len(pattern) or (len(tried[-1]) if tried else 0)
    if not (pattern or length or has) or "<" in arg:
        return "That pattern could not be read. " + HOW
    length = len(pattern) or length
    away = [(c, d) for c, d in away if not (d <= len(pattern) and pattern[d - 1] == c)]  # it is there: said twice
    need = has + [a for a, _ in away]
    need = list(dict.fromkeys(need))
    no -= set(need) | set(pattern)  # a letter that is in it and also "not": there is no second one

    def fit(no: set[str], away: list[tuple[str, int]]) -> list[str]:
        """The words that fit these clues. Calls: _all."""
        return [w for w in _all() if (not length or len(w) == length) and w not in tried and not (set(w) & no) and all(c in w for c in need)
                and all(p in ("?", c) for p, c in zip(pattern, w)) and not any(d <= len(w) and w[d - 1] == c for c, d in away)]

    fits = fit(no, away)
    if not fits:  # one clue read wrong is the usual reason: say which one it could be
        maybe = [(f"{c} is not ruled out", fit(no - {c}, away)) for c in sorted(no)] + [(f"{c} can be at {d}", fit(no, [a for a in away if a != (c, d)])) for c, d in away]
        maybe = [f"{why}: {', '.join(f[:4])}" for why, f in maybe if f]
        return "No word fits all of that, so one clue was read wrong. " + (f"Words that fit if {'; or if '.join(maybe[:6])}. Try the one that agrees with the answers on the screen."
                                                                        if maybe else "Go through the answers again, letter by letter, and write the clues anew.")
    read = "; ".join(x for x in (pattern or f"{length} letters", "has " + " ".join(need) if need else "", "not " + " ".join(sorted(no)) if no else "",
                                 ", ".join(f"{c} not {d}" for c, d in away)) if x)  # a clue it left out shows
    return f"For {read}: {len(fits)} word{'s fit' if len(fits) > 1 else ' fits'}, the most common first: {', '.join(fits[:SHOWN])}."


# Keys by name in [KEYS:...], and what macOS calls them.
KEY_NAMES = {"enter": "return", "return": "return", "space": "space", "backspace": "delete", "escape": "escape", "esc": "escape", "tab": "tab", "up": "up", "down": "down",
          "left": "left", "right": "right"}
# After an attempt at a puzzle or a code: a small model otherwise just tries something that sounds similar.
DEDUCE = ("Work it out before the next try: from every answer so far, list what is certain (and where), what is in it but elsewhere, and what is ruled out. "
           "The next try must fit all of that. This thought may be longer. If the answer is a word, do not think one up. End with "
           "a look-up instead, with exactly what you just worked out: [WORDS:<how many> letters; <letter> at <place>; <letter> not at <place>; has <letters in it somewhere>; no <letters ruled out>] lists the words that fit. "
           "If the screen says it is over, won or lost, there is no next try: DONE, with how it ended.")


def word_of(keys: str) -> str:
    """The word in a run of keys, if it is an attempt at something ("s t a r t enter" -> "start"), else "". Calls: nothing."""
    parts = [p for p in re.split(r"[\s,]+", keys.strip().lower()) if p and p not in KEY_NAMES]
    w = "".join(parts)
    return w if len(w) >= 4 and w.isalnum() and (len(parts) == 1 or all(len(p) == 1 for p in parts)) else ""


@dataclass
class Guesses:
    """The words tried so far in one task. Calls: look_up, word_of."""

    tried: list[str] = field(default_factory=list)  # really entered, with enter (not ones sent back)
    typed: str = ""  # pressed on the page and not entered yet: there is no answer to it to think about
    listed: str = ""  # the last answer to [WORDS]
    bounced: str = ""  # the word last sent back to be looked up
    repeats: int = 0

    @property
    def answered(self) -> bool:
        """Is there an answer to a try to think about? Calls: nothing."""
        return bool(self.tried) and not self.typed

    @property
    def at_words(self) -> bool:
        """Was the last try a word (not a number or a code)? Calls: nothing."""
        return bool(self.tried) and self.tried[-1].isalpha()

    @property
    def unhelpful(self) -> bool:
        """Did the last look-up find nothing that fits all of it? Calls: nothing."""
        return self.listed.startswith("For") or "Words that fit if" in self.listed

    def look_up(self, arg: str) -> str:
        """[WORDS:...]. Calls: look_up."""
        self.listed = look_up(arg, self.tried)
        return self.listed

    def pressed(self, keys: str, entered: bool) -> str:
        """These keys went to the page. What the model has to be told about it, or "". Calls: word_of."""
        word = word_of(keys)
        if entered:
            self.tried += [x for x in [word or self.typed] if x]
            self.typed = ""
            return ""
        self.typed = word or self.typed
        return " It was typed, not entered: if it has to be entered, [KEYS:enter]." if word else ""

    def again(self, keys: str) -> str:
        """Why these keys are not pressed when they are a word that was tried already, or "". Not for ever. Calls: word_of."""
        word = word_of(keys)
        if not word or word not in self.tried or self.repeats >= 6:
            return ""
        self.repeats += 1
        return f"Not pressed: you already tried {word}, and its answer is on the screen. {DEDUCE}"

    def not_looked_up(self, keys: str) -> str:
        """Why a second or later word of the same length is not pressed without a look-up of what fits, or "". Once per word: what the model
        thinks up is often no word at all, or ignores an answer it has just read out. Calls: word_of."""
        word, last = word_of(keys), self.tried[-1] if self.tried else ""
        if not (word.isalpha() and last.isalpha() and len(last) == len(word)) or word in self.listed or self.bounced == word:
            return ""
        self.bounced = word
        return f"Not pressed yet: {word} was thought up, not looked up. From what you just worked out, write the pattern: [WORDS:...]. {HOW}"
