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

FILES = {"a": Path(__file__).parent / "phrases_9b.json", "b": Path(__file__).parent / "phrases_9b_fresh.json"}  # a: tuned on; b: measured once at the end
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


async def write(which: str) -> None:
    """Have the 9B write the phrases, once. Calls: engine.complete."""
    from clack_brain.llm.engine import ChatMessage, GenParams

    e, out, dropped = await engine(), [], 0
    for said, meaning, want in {"a": SEEDS, "b": SEEDS_B}[which]:
        text = await e.complete([ChatMessage("system", PROMPT), ChatMessage("user", said)], GenParams(max_tokens=420, temperature=1.0, top_p=0.95, top_k=0, presence_penalty=0.8))
        lines = {re.sub(r"^[\d\-.*)\s]+", "", x).strip().strip('"“”') for x in text.splitlines()}
        good = [x for x in lines if len(x.split()) > 1 and x.lower() != said.lower() and kept(x, want)]
        good = [x for x in good if not (said.startswith("mark ") and re.search(r"\bMark\b", x))]  # it took "mark" for somebody's name: another meaning
        dropped += len(lines) - len(good)
        out += [{"seed": said, "said": x, "want": meaning} for x in sorted(good)]
    FILES[which].write_text(json.dumps(out, indent=0) + "\n")
    print(f"{len(out)} phrases kept, {dropped} dropped (a detail was missing)")


# Other commands and other details, for a number nothing was tuned on.
SEEDS_B: list[tuple[str, dict, list]] = [
    ("remind me to water the plants tonight at 9", {"op": "reminder.add", "title": "water the plants", "due": "2027-05-11T21:00"}, ["plants", ["9", "nine"]]),
    ("remind me to renew my passport on June 3rd", {"op": "reminder.add", "title": "renew my passport", "due": "2027-06-03"}, ["passport", "june", ["3", "third"]]),
    ("remind me in two hours to check the oven", {"op": "reminder.add", "title": "check the oven", "due": "2027-05-11T15:05"}, ["oven", ["two hours", "2 hours"]]),
    ("add pick up the dry cleaning to my reminders", {"op": "reminder.add", "title": "pick up the dry cleaning", "due": ""}, ["dry cleaning"]),
    ("tick off water the plants in my reminders", {"op": "reminder.done", "title": "water the plants"}, ["plants"]),
    ("push the reminder about the passport to next Monday", {"op": "reminder.move", "title": "the passport", "due": "2027-05-17"}, ["passport", "monday"]),
    ("put a haircut in my calendar on Saturday at 11 am", {"op": "event.add", "title": "haircut", "start": "2027-05-15T11:00"}, ["haircut", "saturday", ["11", "eleven"]]),
    ("schedule a call with Omar tomorrow at 4 pm", {"op": "event.add", "title": "call with Omar", "start": "2027-05-12T16:00"}, ["omar", "tomorrow", ["4", "four"]]),
    ("move the haircut to Sunday at 10 am", {"op": "event.move", "title": "haircut", "start": "2027-05-16T10:00"}, ["haircut", "sunday", ["10", "ten"]]),
    ("make a note that the wifi code is sunflower", {"op": "note.add", "text": "the wifi code is sunflower"}, ["sunflower"]),
    ("write a note saying call the plumber", {"op": "note.add", "text": "call the plumber"}, ["plumber"]),
    ("rename notes.txt to ideas", {"op": "file.rename", "what": "notes.txt", "to": "ideas"}, ["notes.txt", "ideas"]),
    ("move report.docx to the desktop", {"op": "file.move", "what": "report.docx", "to": "Desktop"}, ["report.docx", "desktop"]),
    ("make a new folder called Taxes in my documents", {"op": "file.folder", "name": "Taxes", "folder": "Documents"}, ["taxes", "documents", "folder"]),
    ("move draft.pages to the trash", {"op": "file.trash", "what": "draft.pages"}, ["draft.pages"]),
    ("open budget.xlsx", {"op": "file.open", "what": "budget.xlsx"}, ["budget.xlsx"]),
    ("turn the volume up", {"op": "volume", "by": "+"}, [["volume", "loud"]]), ("set the volume to 60 percent", {"op": "volume", "to": 60}, [["60", "sixty"]]), ("mute the sound", {"op": "volume", "mute": True}, [["mute", "silen"]]),
    ("turn off the wifi", {"op": "wifi", "on": False}, [["wifi", "wi-fi"]]), ("switch to dark mode", {"op": "dark", "on": True}, ["dark"]),
    ("play the next song", {"op": "media", "do": "next"}, [["next", "skip"]]), ("pause the podcast", {"op": "media", "do": "pause"}, ["podcast"]),
    ("set a timer for 25 minutes", {"op": "timer", "seconds": 1500}, [["25", "twenty five", "twenty-five"]]), ("take a screenshot", {"op": "screenshot", "what": "screen"}, [["screenshot", "screen shot"]]),
    ("make this window full screen", {"op": "window", "do": "fullscreen"}, [["full screen", "fullscreen"]]), ("put this window on the right half", {"op": "window", "do": "right"}, ["window", "right"]),
    ("close this window", {"op": "window", "do": "close"}, ["window"]), ("reopen the tab I just closed", {"op": "tab", "do": "reopen"}, ["tab"]), ("go to the next tab", {"op": "tab", "do": "next"}, ["next", "tab"]),
    ("quit Slack", {"op": "app", "do": "quit", "name": "Slack"}, ["slack"]), ("draft an email to omar@example.com about the invoice", {"op": "mail.draft", "to": "omar@example.com", "subject": ["the invoice", "invoice"]}, ["omar@example.com", "invoice"]),
]
FREE_TEXT = ("title", "text", "subject", "body")
WANTED = {said: words for said, _, words in SEEDS + SEEDS_B}
_TIME = re.compile(r"\d|noon|tomorrow|day$|^(?:ten|seven|two|three|four|nine|half)|min|hour", re.IGNORECASE)


def meant(got: direct.Op, want: dict, seed: str) -> bool:
    """Is it what was meant? The action and every exact field (times, names of files, numbers) have to be the same. A title is right in the words
    that were said ("dial Aunt May" for "call Aunt May"): it has what matters in it, and nothing that belongs elsewhere (a time, "me").
    Calls: direct.Op.same, direct.sure."""
    if got.same(want):
        return True
    exact = {k: v for k, v in want.items() if k not in FREE_TEXT}
    mine = direct.Op(got.op, {k: v for k, v in got.args.items() if k not in FREE_TEXT})
    texts = [str(got.args.get(k, "")) for k in FREE_TEXT if k in want]
    need = [w for w in WANTED[seed] if not _TIME.search(w[0] if isinstance(w, list) else w)]
    need = [w for w in need if any(x in " ".join(str(want[k]).lower() for k in FREE_TEXT if k in want) for x in (w if isinstance(w, list) else [w]))]
    return mine.same(exact) and bool(texts) and all(texts) and kept(" ".join(texts), need) and direct.sure(got) and len(" ".join(texts).split()) <= len(" ".join(str(want[k]) for k in FREE_TEXT if k in want).split()) + 5


async def measure(which: str, fill: bool, verbose: bool) -> None:
    """Calls: direct.parse / fill, meant."""
    rows, e = json.loads(FILES[which].read_text()), await engine() if fill else None
    count, bad, by_op = Counter(), [], Counter()
    for r in rows:
        got = direct.parse(r["said"], NOW, "Finder" if "file" in r["want"]["op"] else "")
        if got is None and fill:
            got = await direct.fill(r["said"], e, NOW, "Finder" if "file" in r["want"]["op"] else "")
        how = "left" if got is None else "right" if meant(got, r["want"], r["seed"]) else "WRONG"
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
    ap.add_argument("--set", default="a", choices=["a", "b"], help="a: the one that was tuned on; b: the fresh one, to be measured once at the end")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    asyncio.run(write(a.set) if a.write else measure(a.set, a.fill, a.v))


if __name__ == "__main__":
    main()
