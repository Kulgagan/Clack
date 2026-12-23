"""Words that fit a pattern, for [WORDS:...] in the act loop: crosswords, hangman, anagrams, word games, a half-read word.

A small model knows what a clue means but is poor at thinking of a word that fits it: spelling is not how it sees words.
Looking one up is quick and exact. It knows nothing about any game: the model reads the clues and writes the pattern.

Calls: dictation/data/en_common_words.txt (most common first), /usr/share/dict/words (what is a real word; part of macOS).
Needs: nothing else. Used by: act.ActLoop, tests.
"""

from __future__ import annotations

import re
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
