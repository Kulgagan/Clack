"""Learned vocabulary from the user's corrections (BUILD.md 15.6)."""

from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "en_common_words.txt"
_TOKEN = re.compile(r"[\w'\-]+", re.UNICODE)


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    try:
        return frozenset(DATA.read_text().split())
    except OSError:
        return frozenset()


@dataclass
class VocabEntry:
    word: str
    heard_as: list[str] = field(default_factory=list)
    last_used: float = field(default_factory=time.time)


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text)


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def learn_from_edit(inserted: str, now: str, common: frozenset[str] | None = None) -> list[tuple[str, str]]:
    """Return (heard_as, word) pairs for 1-to-1 word replacements worth learning."""
    common = common_words() if common is None else common
    a, b = tokens(inserted), tokens(now)
    sm = difflib.SequenceMatcher(a=[x.lower() for x in a], b=[x.lower() for x in b], autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace" or (i2 - i1) != (j2 - j1):
            continue
        for k in range(i2 - i1):
            old, new = a[i1 + k], b[j1 + k]
            if _norm(old) == _norm(new):
                continue  # case or punctuation only
            if new.lower() in common:
                continue
            if not re.search(r"[A-Za-z]", new):
                continue
            out.append((old, new))
    return out


class Dictionary:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: list[VocabEntry] = []
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text())
                self.entries = [VocabEntry(**e) for e in raw.get("entries", raw if isinstance(raw, list) else [])]
            except (json.JSONDecodeError, TypeError):
                self.entries = []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"entries": [asdict(e) for e in self.entries]}, indent=1))

    def find(self, word: str) -> VocabEntry | None:
        return next((e for e in self.entries if e.word == word), None)

    def add(self, heard_as: str, word: str) -> VocabEntry:
        e = self.find(word)
        if e is None:
            e = VocabEntry(word=word, heard_as=[])
            self.entries.append(e)
        if heard_as and heard_as.lower() not in (h.lower() for h in e.heard_as) and heard_as.lower() != word.lower():
            e.heard_as.append(heard_as)
        e.last_used = time.time()
        self.save()
        return e

    def learn(self, inserted: str, now: str) -> list[tuple[str, str]]:
        pairs = learn_from_edit(inserted, now)
        for old, new in pairs:
            self.add(old, new)
        return pairs

    def apply(self, text: str) -> str:
        """Replace whole-word, case-insensitive heard_as matches with the word."""
        used = False
        for e in self.entries:
            for h in e.heard_as:
                pat = re.compile(rf"(?<![\w']){re.escape(h)}(?![\w'])", re.IGNORECASE)
                if pat.search(text):
                    text = pat.sub(e.word, text)
                    e.last_used = time.time()
                    used = True
        if used:
            self.save()
        return text

    def prompt_words(self, limit: int = 100) -> list[str]:
        return [e.word for e in sorted(self.entries, key=lambda e: -e.last_used)[:limit]]

    def replace_all(self, entries: list[dict]) -> None:
        self.entries = [VocabEntry(word=e["word"], heard_as=list(e.get("heard_as", [])), last_used=e.get("last_used", time.time())) for e in entries if e.get("word")]
        self.save()
