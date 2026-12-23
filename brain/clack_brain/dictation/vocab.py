"""Learned vocabulary from the user's corrections (BUILD.md 15.6).

When the user fixes a dictated word within about 20 s, the shell reports the
before/after text; this file finds 1-to-1 word replacements that are not
common English words and stores them in dictionary.json. Later dictations apply
them before cleanup, and the words are listed in the cleanup prompt.

Calls: difflib, json, files.
Needs: dictation/data/en_common_words.txt (46,982 common words, FrequencyWords
    CC BY-SA 4.0) and a path for dictionary.json (server.py passes one in the data folder).
Used by: server.Brain (owns the Dictionary), dictation/flow.py (apply, prompt_words,
    learn), home_api.py (Home > Dictation editor).
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from .. import files

log = logging.getLogger(__name__)
DATA = Path(__file__).parent / "data" / "en_common_words.txt"
_TOKEN = re.compile(r"[\w'\-]+", re.UNICODE)


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    """Load (once) the common-English word list; empty if the file is missing.

    Calls: nothing. Needs: dictation/data/en_common_words.txt.
    """
    try:
        return frozenset(DATA.read_text().split())
    except OSError:
        return frozenset()


@dataclass
class VocabEntry:
    """A learned word, the spellings it was misheard as, and when it was last used.

    Calls: nothing. Needs: nothing.
    """

    word: str
    heard_as: list[str] = field(default_factory=list)
    last_used: float = field(default_factory=time.time)


def tokens(text: str) -> list[str]:
    """Split text into word tokens (keeps apostrophes and hyphens).

    Calls: nothing. Needs: nothing from other files.
    """
    return _TOKEN.findall(text)


def _norm(w: str) -> str:
    """Lowercase and strip punctuation, to ignore case-only or punctuation-only edits.

    Calls: nothing. Needs: nothing from other files.
    """
    return re.sub(r"[^\w]", "", w.lower())


def learn_from_edit(inserted: str, now: str, common: frozenset[str] | None = None) -> list[tuple[str, str]]:
    """Return (heard_as, word) pairs for 1-to-1 word replacements worth learning.

    Calls: tokens, _norm, common_words, difflib.SequenceMatcher.
    Needs: the inserted text and the field's current text (from the shell's EditWatcher.swift).
    """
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
    """The learned vocabulary stored in dictionary.json.

    Calls: learn_from_edit, json. Needs: a file path in the data folder.
    """

    def __init__(self, path: Path) -> None:
        """Open the dictionary file (missing = empty). Calls: load. Needs: the path."""
        self.path = path
        self.entries: list[VocabEntry] = []
        self.load()

    def load(self) -> None:
        """Read entries from disk; a corrupt file gives an empty dictionary.

        Calls: json.loads. Needs: nothing from other files.
        """
        if self.path.exists():
            try:
                raw = json.loads(files.read_text(self.path))
                self.entries = [VocabEntry(word=str(e["word"]), heard_as=[str(h) for h in e.get("heard_as", [])], last_used=float(e.get("last_used") or time.time()))
                                for e in (raw.get("entries", []) if isinstance(raw, dict) else raw)]
            except (ValueError, TypeError, KeyError, AttributeError):
                files.set_aside(self.path)
                self.entries = []

    def save(self) -> None:
        """Write all entries to dictionary.json. A full disk does not keep words from being dictated. Calls: files.write_text."""
        try:
            files.write_text(self.path, json.dumps({"entries": [asdict(e) for e in self.entries]}, indent=1))
        except OSError as exc:
            log.warning("the dictionary could not be saved (%s)", exc.strerror)

    def find(self, word: str) -> VocabEntry | None:
        """Entry for an exact word, or None. Calls: nothing. Needs: nothing."""
        return next((e for e in self.entries if e.word == word), None)

    def add(self, heard_as: str, word: str) -> VocabEntry:
        """Add a word (or a new misheard spelling of it) and save.

        Calls: find, save. Needs: nothing from other files.
        """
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
        """Learn every replacement found in an observed edit; returns the pairs.

        Calls: learn_from_edit, add. Needs: the texts from dictation.edit_observed.
        """
        pairs = learn_from_edit(inserted, now)
        for old, new in pairs:
            self.add(old, new)
        return pairs

    def apply(self, text: str) -> str:
        """Replace whole-word, case-insensitive heard_as matches with the word.

        Calls: save (when anything was replaced). Needs: nothing from other files.
        """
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
        """Most recently used words, for the cleanup prompt's {VOCAB}.

        Calls: nothing. Needs: nothing from other files.
        """
        return [e.word for e in sorted(self.entries, key=lambda e: -e.last_used)[:limit]]

    def replace_all(self, entries: list[dict]) -> None:
        """Replace the whole dictionary (Home > Dictation save) and write it.

        Calls: save. Needs: entry dicts from home_api.py.
        """
        self.entries = [VocabEntry(word=e["word"], heard_as=list(e.get("heard_as", [])), last_used=e.get("last_used", time.time())) for e in entries if e.get("word")]
        self.save()
