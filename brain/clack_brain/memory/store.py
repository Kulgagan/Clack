"""Plain-markdown memory and logs (BUILD.md 16).

Layout under the app support dir:
  memory/PROFILE.md, memory/VOLATILE.md
  conversations/YYYY-MM-DD/<conv_id>.jsonl
  screen_log.jsonl, daily/YYYY-MM-DD.md, scenes/<scene_id>.json
  dictionary.json, metrics/turns.jsonl
No screenshots or audio are ever written here.

Calls: rapidfuzz (deduping and forgetting facts), json.
Needs: the data folder from settings.app_support_dir (passed in by server.py).
Used by: server.Brain (owns it as brain.memory), turn.py (REMEMBER / FORGET / SEEN,
    turn records, L1 memory), dictation/flow.py (metrics), memory/summarize.py
    (daily summaries), scene3d/manager.py (scenes), home_api.py (History, Memory,
    Debug tabs).
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

DEDUPE_RATIO = 85
FORGET_RATIO = 70
VOLATILE_CAP = 40
ANSWER_STYLE_HEADING = "## Answer style"
STYLE_WORDS = re.compile(
    r"\b(answer|answers|reply|replies|respond|talk|speak|explain|explanations?|short|shorter|brief|concise|"
    r"detail|detailed|verbose|tone|formal|casual|language|jokes?|sentences?|words)\b",
    re.IGNORECASE,
)

PROFILE_TEMPLATE = "# Profile\n\n" + ANSWER_STYLE_HEADING + "\n"
VOLATILE_TEMPLATE = "# Working on\n"


def _is_fact(line: str) -> bool:
    """True for a markdown bullet line ("- fact"). Calls: nothing. Needs: nothing."""
    return line.lstrip().startswith("- ")


def _fact_text(line: str) -> str:
    """The text of a bullet line without "- ". Calls: nothing. Needs: nothing."""
    return line.lstrip()[2:].strip()


class MemoryStore:
    """All of Sidekick's on-disk memory and logs.

    Calls: rapidfuzz, json. Needs: a root folder (the app support dir).
    """

    def __init__(self, root: Path) -> None:
        """Create the folder layout and the PROFILE / VOLATILE templates if missing.

        Calls: nothing from other files. Needs: a writable root folder.
        """
        self.root = root
        self.mem_dir = root / "memory"
        self.mem_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("conversations", "daily", "scenes", "metrics"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        self.profile_path = self.mem_dir / "PROFILE.md"
        self.volatile_path = self.mem_dir / "VOLATILE.md"
        if not self.profile_path.exists():
            self.profile_path.write_text(PROFILE_TEMPLATE)
        if not self.volatile_path.exists():
            self.volatile_path.write_text(VOLATILE_TEMPLATE)
        self._lock = threading.Lock()

    # ----------------------------------------------------------- markdown
    def _path(self, kind: str) -> Path:
        """PROFILE.md for "profile", VOLATILE.md otherwise. Calls: nothing. Needs: nothing."""
        return self.profile_path if kind == "profile" else self.volatile_path

    def read(self, kind: str) -> str:
        """Read PROFILE.md or VOLATILE.md. Calls: _path. Needs: nothing."""
        return self._path(kind).read_text()

    def write(self, kind: str, text: str) -> None:
        """Overwrite PROFILE.md or VOLATILE.md (Home > Memory editor). Calls: _path. Needs: nothing."""
        self._path(kind).write_text(text if text.endswith("\n") else text + "\n")

    def facts(self, kind: str) -> list[str]:
        """Bullet facts in a memory file. Calls: read, _is_fact, _fact_text. Needs: nothing."""
        return [_fact_text(l) for l in self.read(kind).splitlines() if _is_fact(l)]

    def remember(self, kind: str, fact: str) -> str:
        """Append '- fact'. A line with ratio > 85 is replaced. Returns the action.

        Style facts go under "## Answer style" in PROFILE.md; VOLATILE.md keeps at most 40.

        Calls: read, write, rapidfuzz.fuzz.ratio. Needs: the fact from a
            [REMEMBER:profile|volatile:...] tag (turn.py).
        """
        fact = fact.strip().rstrip(".") + "."
        fact = fact.replace("—", ", ")
        with self._lock:
            lines = self.read(kind).splitlines()
            for i, line in enumerate(lines):
                if _is_fact(line) and fuzz.ratio(_fact_text(line).lower(), fact.lower()) > DEDUPE_RATIO:
                    del lines[i]
                    action = "replaced"
                    break
            else:
                action = "added"
            if kind == "profile" and STYLE_WORDS.search(fact):
                if ANSWER_STYLE_HEADING not in lines:
                    lines += ["", ANSWER_STYLE_HEADING]
                idx = lines.index(ANSWER_STYLE_HEADING) + 1
                while idx < len(lines) and _is_fact(lines[idx]):
                    idx += 1
                lines.insert(idx, f"- {fact}")
            elif kind == "profile":
                # general facts go above the Answer style section
                if ANSWER_STYLE_HEADING in lines:
                    idx = lines.index(ANSWER_STYLE_HEADING)
                    while idx > 0 and not lines[idx - 1].strip():
                        idx -= 1
                    lines.insert(idx, f"- {fact}")
                else:
                    lines.append(f"- {fact}")
            else:
                lines.append(f"- {fact}")
                fact_idx = [i for i, l in enumerate(lines) if _is_fact(l)]
                while len(fact_idx) > VOLATILE_CAP:
                    del lines[fact_idx[0]]
                    fact_idx = [i for i, l in enumerate(lines) if _is_fact(l)]
            self.write(kind, "\n".join(lines))
        return action

    def forget(self, kind: str, text: str) -> str | None:
        """Remove the best-matching line if its score > 70. Returns the removed fact.

        Calls: read, write, rapidfuzz.fuzz.WRatio. Needs: the text of a [FORGET:...] tag (turn.py).
        """
        with self._lock:
            lines = self.read(kind).splitlines()
            best, best_i = 0.0, -1
            for i, line in enumerate(lines):
                if not _is_fact(line):
                    continue
                s = fuzz.WRatio(text.lower(), _fact_text(line).lower())
                if s > best:
                    best, best_i = s, i
            if best_i >= 0 and best > FORGET_RATIO:
                removed = _fact_text(lines[best_i])
                del lines[best_i]
                self.write(kind, "\n".join(lines))
                return removed
        return None

    # --------------------------------------------------------------- logs
    def _append_jsonl(self, path: Path, rec: dict[str, Any]) -> None:
        """Append one JSON line to a file, under the store's lock.

        Calls: json.dumps. Needs: nothing from other files.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def log_turn(self, conv_id: str, rec: dict[str, Any], day: date | None = None) -> None:
        """Append a turn record to conversations/<date>/<conv_id>.jsonl.

        Calls: _append_jsonl. Needs: the record built by turn.py.
        """
        d = (day or date.today()).isoformat()
        self._append_jsonl(self.root / "conversations" / d / f"{conv_id}.jsonl", rec)

    def log_screen(self, app: str, window: str, seen: str) -> None:
        """Append a [SEEN:...] description to screen_log.jsonl.

        Calls: _append_jsonl. Needs: app/window from the shell and the SEEN text (turn.py).
        """
        self._append_jsonl(self.root / "screen_log.jsonl", {
            "ts": datetime.now().isoformat(timespec="seconds"), "app": app, "window_title": window, "seen": seen,
        })

    def log_metrics(self, rec: dict[str, Any]) -> None:
        """Append a metrics row to metrics/turns.jsonl.

        Calls: _append_jsonl. Needs: metrics from turn.py / dictation/flow.py.
        """
        self._append_jsonl(self.root / "metrics" / "turns.jsonl", rec)

    def turns_for_day(self, day: date) -> list[dict[str, Any]]:
        """Every turn record of a day, sorted by time (for daily summaries).

        Calls: json.loads. Needs: nothing from other files.
        """
        out = []
        d = self.root / "conversations" / day.isoformat()
        if not d.exists():
            return out
        for p in sorted(d.glob("*.jsonl")):
            for line in p.read_text().splitlines():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        out.sort(key=lambda r: r.get("ts", ""))
        return out

    def conversation_days(self) -> list[str]:
        """Days that have conversations, newest first (Home > History). Calls: nothing. Needs: nothing."""
        return sorted((p.name for p in (self.root / "conversations").iterdir() if p.is_dir()), reverse=True)

    def conversations(self, day: str) -> list[dict[str, Any]]:
        """A day's conversations with their turns, newest first (Home > History).

        Calls: json.loads. Needs: nothing from other files.
        """
        out = []
        for p in sorted((self.root / "conversations" / day).glob("*.jsonl")):
            turns = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
            if turns:
                out.append({"conv_id": p.stem, "turns": turns, "start": turns[0].get("ts")})
        out.sort(key=lambda c: c.get("start") or "", reverse=True)
        return out

    def recent_metrics(self, n: int = 50) -> list[dict[str, Any]]:
        """Last n metrics rows (Home > Debug). Calls: json.loads. Needs: nothing."""
        p = self.root / "metrics" / "turns.jsonl"
        if not p.exists():
            return []
        lines = p.read_text().splitlines()[-n:]
        return [json.loads(l) for l in lines if l.strip()]

    # -------------------------------------------------------------- daily
    def daily_path(self, day: date) -> Path:
        """Path of daily/<date>.md. Calls: nothing. Needs: nothing."""
        return self.root / "daily" / f"{day.isoformat()}.md"

    def write_daily(self, day: date, text: str) -> None:
        """Write a day's summary. Calls: daily_path. Needs: text from memory/summarize.py."""
        self.daily_path(day).write_text(text.strip() + "\n")

    def recent_daily(self, n: int = 2, before: date | None = None) -> list[str]:
        """The last n daily summaries before a date, as "Weekday Mon DD: text" (for L1).

        Calls: nothing from other files. Needs: nothing.
        """
        before = before or date.today()
        files = sorted((self.root / "daily").glob("*.md"), reverse=True)
        out = []
        for p in files:
            try:
                d = date.fromisoformat(p.stem)
            except ValueError:
                continue
            if d >= before:
                continue
            out.append(f"{d.strftime('%A %b %d')}: {p.read_text().strip()}")
            if len(out) >= n:
                break
        return out

    def days_needing_summary(self, today: date | None = None, lookback: int = 7) -> list[date]:
        """Past days (up to a week) with conversations but no summary yet.

        Calls: daily_path. Needs: nothing from other files.
        """
        today = today or date.today()
        out = []
        for i in range(1, lookback + 1):
            d = today - timedelta(days=i)
            if (self.root / "conversations" / d.isoformat()).exists() and not self.daily_path(d).exists():
                out.append(d)
        return out

    # ------------------------------------------------------------- scenes
    def save_scene(self, scene_id: str, scene: dict[str, Any]) -> Path:
        """Write scenes/<id>.json. Calls: json.dumps. Needs: a validated scene (scene3d/manager.py)."""
        p = self.root / "scenes" / f"{scene_id}.json"
        p.write_text(json.dumps(scene, indent=1))
        return p

    def load_scene(self, scene_id: str) -> dict[str, Any] | None:
        """Read scenes/<id>.json, or None if missing. Calls: json.loads. Needs: nothing."""
        p = self.root / "scenes" / f"{scene_id}.json"
        return json.loads(p.read_text()) if p.exists() else None
