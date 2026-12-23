"""Direct actions in words somebody else chose: the 9B says every command in other ways, and the parser has to understand them.

Phrases written by the author of the rules prove little: the rules know them. So the model gets 40 commands with a known
meaning and writes ten other ways to say each (temperature 1). A phrase that lost or changed a detail (another time, another
name) is dropped by a check in code, which looks for the details and not at what the parser made of it. What is left is saved once
(phrases_9b.json) so that every later version is measured on the same phrases.

Counted: right (action and every field), left to the screen or the model (slower, but not wrong), and WRONG (another action or a
wrong field), which is the one that must not happen. --fill also lets the 9B copy the fields out of what the parser left.

Calls: the 9B, direct.parse / unclear / fill. Needs: ~/models/Qwen3.5-9B-mlx-4bit for --write and --fill.

Usage:
  uv run --project brain python bench/phrases_eval.py --write      # once
  uv run --project brain python bench/phrases_eval.py [--fill] [-v]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from clack_brain import direct

FILE = Path(__file__).parent / "phrases_9b.json"
NOW = datetime(2027, 5, 11, 13, 5)  # a Tuesday

# (a plain way to say it, what it means, words a paraphrase has to keep: a list means one of these)
SEEDS: list[tuple[str, dict, list]] = [
    ("remind me to feed the cat at 7 pm", {"op": "reminder.add", "title": "feed the cat", "due": "2027-05-11T19:00"}, ["cat", ["7", "seven"]]),
    ("remind me to call Aunt May tomorrow at 10 am", {"op": "reminder.add", "title": "call Aunt May", "due": "2027-05-12T10:00"}, ["aunt may", "tomorrow", ["10", "ten"]]),
    ("remind me in 30 minutes to move the laundry", {"op": "reminder.add", "title": "move the laundry", "due": "2027-05-11T13:35"}, ["laundry", ["30 min", "thirty min", "half an hour", "half hour"]]),
    ("remind me on Friday to submit the report", {"op": "reminder.add", "title": "submit the report", "due": "2027-05-14"}, ["report", "friday"]),
    ("add buy stamps to my reminders", {"op": "reminder.add", "title": "buy stamps", "due": ""}, ["stamps"]),
    ("mark buy stamps as done in my reminders", {"op": "reminder.done", "title": "buy stamps"}, ["stamps"]),
    ("move my reminder about the report to Monday at 9 am", {"op": "reminder.move", "title": "report", "due": "2027-05-17T09:00"}, ["report", "monday", ["9", "nine"]]),
    ("add a dentist appointment to my calendar on Thursday at 2 pm", {"op": "event.add", "title": "dentist appointment", "start": "2027-05-13T14:00"}, ["dentist", "thursday", ["2", "two"], ["calendar", "schedule", "agenda"]]),
    ("put lunch with Maya on my calendar tomorrow at noon", {"op": "event.add", "title": "lunch with Maya", "start": "2027-05-12T12:00"}, ["maya", "tomorrow", ["noon", "12", "midday"], ["calendar", "schedule", "agenda"]]),
    ("move the dentist appointment to Friday at 4 pm", {"op": "event.move", "title": "dentist appointment", "start": "2027-05-14T16:00"}, ["dentist", "friday", ["4", "four"]]),
    ("make a note that says the spare key is under the pot", {"op": "note.add", "text": "the spare key is under the pot"}, ["spare key", "under the pot", ["note", "jot", "write"]]),
    ("rename budget.xlsx to family budget", {"op": "file.rename", "what": "budget.xlsx", "to": "family budget"}, ["budget.xlsx", "family budget"]),
    ("move contract.pdf to my documents folder", {"op": "file.move", "what": "contract.pdf", "to": "Documents"}, ["contract.pdf", "documents"]),
    ("copy photo.jpg to the desktop", {"op": "file.copy", "what": "photo.jpg", "to": "Desktop"}, ["photo.jpg", "desktop", ["copy", "duplicate"]]),
    ("make a new folder on my desktop called Holiday", {"op": "file.folder", "name": "Holiday", "folder": "Desktop"}, ["holiday", "desktop", "folder"]),
    ("move old-notes.txt to the trash", {"op": "file.trash", "what": "old-notes.txt"}, ["old-notes.txt"]),
    ("find the file called insurance.pdf", {"op": "file.find", "what": "insurance.pdf"}, ["insurance.pdf"]),
    ("open the most recent file in my downloads", {"op": "file.open", "what": "latest", "folder": "Downloads"}, ["download"]),
    ("open taxes.pdf", {"op": "file.open", "what": "taxes.pdf"}, ["taxes.pdf"]),
    ("turn the volume up", {"op": "volume", "by": "+"}, []), ("turn the volume down", {"op": "volume", "by": "-"}, []),
    ("set the volume to 35 percent", {"op": "volume", "to": 35}, [["35", "thirty"]]), ("mute my Mac", {"op": "volume", "mute": True}, []), ("unmute my Mac", {"op": "volume", "mute": False}, []),
    ("turn on dark mode", {"op": "dark", "on": True}, []), ("switch to light mode", {"op": "dark", "on": False}, []),
    ("turn off the Wi-Fi", {"op": "wifi", "on": False}, [["wi-fi", "wifi", "wireless"]]), ("turn the Wi-Fi back on", {"op": "wifi", "on": True}, [["wi-fi", "wifi", "wireless"]]),
    ("pause the music", {"op": "media", "do": "pause"}, []), ("skip to the next song", {"op": "media", "do": "next"}, []),
    ("set a timer for 8 minutes", {"op": "timer", "seconds": 480}, [["8", "eight"]]), ("cancel the timer", {"op": "timer", "cancel": True}, []),
    ("take a screenshot of the whole screen", {"op": "screenshot", "what": "screen"}, []), ("take a screenshot of this window", {"op": "screenshot", "what": "window"}, ["window"]),
    ("put this window on the left half of the screen", {"op": "window", "do": "left"}, ["left"]), ("minimize this window", {"op": "window", "do": "minimise"}, []),
    ("open a new tab", {"op": "tab", "do": "new"}, ["tab"]), ("close this tab", {"op": "tab", "do": "close"}, ["tab"]),
    ("quit Spotify", {"op": "app", "do": "quit", "name": "Spotify"}, ["spotify"]),
    ("draft an email to nina@example.com about the picnic", {"op": "mail.draft", "to": "nina@example.com", "subject": "the picnic"}, ["nina@example.com", "picnic"]),
]
PROMPT = """People talk to a helper on their Mac. You are given one command. Write 10 other ways that 10 different people might say exactly the same command out loud: short and long, polite and blunt, casual, with a filler word now and then.
Keep every detail (names, file names, times, days) exactly. Do not add anything to be done. One per line, no numbers, no quotes."""


async def engine():
    """Calls: make_engine."""
    from clack_brain.llm.factory import make_engine
    from clack_brain.llm.profiles import load_models_config

    cfg = load_models_config()
    e = make_engine(cfg.models[cfg.profiles["balanced"]["talk"]])
    await e.load()
    return e


def kept(q: str, want: list) -> bool:
    """Did the paraphrase keep every detail? Looks only at the words. Calls: nothing."""
    t = q.lower()
    return all(any(re.search(rf"(?<!\w){re.escape(x)}", t) for x in (w if isinstance(w, list) else [w])) for w in want)


async def write() -> None:
    """Have the 9B write the phrases, once. Calls: engine.complete."""
    from clack_brain.llm.engine import ChatMessage, GenParams

    e, out, dropped = await engine(), [], 0
    for said, meaning, want in SEEDS:
        text = await e.complete([ChatMessage("system", PROMPT), ChatMessage("user", said)], GenParams(max_tokens=420, temperature=1.0, top_p=0.95, top_k=0, presence_penalty=0.8))
        lines = {re.sub(r"^[\d\-.*)\s]+", "", x).strip().strip('"“”') for x in text.splitlines()}
        good = [x for x in lines if len(x.split()) > 1 and x.lower() != said.lower() and kept(x, want)]
        dropped += len(lines) - len(good)
        out += [{"seed": said, "said": x, "want": meaning} for x in sorted(good)]
    FILE.write_text(json.dumps(out, indent=0) + "\n")
    print(f"{len(out)} phrases kept, {dropped} dropped (a detail was missing)")


async def measure(fill: bool, verbose: bool) -> None:
    """Calls: direct.parse / fill."""
    rows, e = json.loads(FILE.read_text()), await engine() if fill else None
    count, bad, by_op = Counter(), [], Counter()
    for r in rows:
        got = direct.parse(r["said"], NOW, "Finder" if "file" in r["want"]["op"] else "")
        if got is None and fill:
            got = await direct.fill(r["said"], e, NOW)
        how = "left" if got is None else "right" if got.same(r["want"]) else "WRONG"
        count[how] += 1
        by_op[r["want"]["op"], how] += 1
        if how != "right":
            bad.append((how, r["said"], r["want"], None if got is None else {"op": got.op, **got.args}))
    n = len(rows)
    print(f"{n} phrases: right {count['right']} ({count['right'] / n:.1%}), left to the screen {count['left']} ({count['left'] / n:.1%}), wrong {count['WRONG']} ({count['WRONG'] / n:.1%})")
    print("not right by action:", ", ".join(f"{op} {sum(v for (o, h), v in by_op.items() if o == op and h != 'right')}/{sum(v for (o, h), v in by_op.items() if o == op)}" for op in sorted({o for o, h in by_op if h != "right"})))
    for how, said, want, got in bad if verbose else []:
        print(f"  {how}: {said!r}\n        want {want}\n        got  {got}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--fill", action="store_true")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    asyncio.run(write() if a.write else measure(a.fill, a.v))


if __name__ == "__main__":
    main()
