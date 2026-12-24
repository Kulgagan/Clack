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

FILES = {"a": Path(__file__).parent / "phrases_9b.json", "b": Path(__file__).parent / "phrases_9b_fresh.json", "c": Path(__file__).parent / "phrases_9b_third.json", "d": Path(__file__).parent / "phrases_9b_fourth.json"}
# a, b and c were tuned on, b and c after they were measured fresh (76.0% and 72.7% right, 5.5% and 4.2% wrong); d: fresh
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
    for said, meaning, want in {"a": SEEDS, "b": SEEDS_B, "c": SEEDS_C, "d": SEEDS_D}[which]:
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
# And once more, after what b showed was fixed.
SEEDS_C: list[tuple[str, dict, list]] = [
    ("remind me to take out the recycling tomorrow morning at 8", {"op": "reminder.add", "title": "take out the recycling", "due": "2027-05-12T08:00"}, ["recycling", "tomorrow", ["8", "eight"]]),
    ("remind me on Sunday to call grandma", {"op": "reminder.add", "title": "call grandma", "due": "2027-05-16"}, ["grandma", "sunday"]),
    ("remind me in 45 minutes to turn off the sprinkler", {"op": "reminder.add", "title": "turn off the sprinkler", "due": "2027-05-11T13:50"}, ["sprinkler", ["45", "forty five", "forty-five"]]),
    ("put order printer ink on my reminders list", {"op": "reminder.add", "title": "order printer ink", "due": ""}, ["printer ink"]),
    ("mark the reminder order printer ink as finished", {"op": "reminder.done", "title": "order printer ink"}, ["printer ink"]),
    ("change the reminder about grandma to Saturday at 5 pm", {"op": "reminder.move", "title": "grandma", "due": "2027-05-15T17:00"}, ["grandma", "saturday", ["5", "five"]]),
    ("add piano lesson to my calendar on Wednesday at 3 pm", {"op": "event.add", "title": "piano lesson", "start": "2027-05-12T15:00"}, ["piano", "wednesday", ["3", "three"], ["calendar", "schedule", "agenda"]]),
    ("schedule dinner with Lena on Friday at 7 pm", {"op": "event.add", "title": "dinner with Lena", "start": "2027-05-14T19:00"}, ["lena", "friday", ["7", "seven"]]),
    ("move the piano lesson to Thursday at 6 pm", {"op": "event.move", "title": "piano lesson", "start": "2027-05-13T18:00"}, ["piano", "thursday", ["6", "six"]]),
    ("make a note that the garage code is blue heron", {"op": "note.add", "text": "the garage code is blue heron"}, ["garage code", "blue heron"]),
    ("rename scan.pdf to insurance letter", {"op": "file.rename", "what": "scan.pdf", "to": "insurance letter"}, ["scan.pdf", "insurance letter"]),
    ("move song.mp3 to my music folder", {"op": "file.move", "what": "song.mp3", "to": "Music"}, ["song.mp3", "music"]),
    ("copy slides.key to my documents", {"op": "file.copy", "what": "slides.key", "to": "Documents"}, ["slides.key", "documents", ["copy", "duplicate"]]),
    ("create a folder named Recipes on the desktop", {"op": "file.folder", "name": "Recipes", "folder": "Desktop"}, ["recipes", "desktop", "folder"]),
    ("delete the file draft-old.docx", {"op": "file.trash", "what": "draft-old.docx"}, ["draft-old.docx"]),
    ("find the file tickets.pdf", {"op": "file.find", "what": "tickets.pdf"}, ["tickets.pdf"]), ("open the document minutes.docx", {"op": "file.open", "what": "minutes.docx"}, ["minutes.docx"]),
    ("lower the volume", {"op": "volume", "by": "-"}, [["volume", "quiet", "sound"]]), ("set the volume to 20 percent", {"op": "volume", "to": 20}, [["20", "twenty"]]), ("unmute the sound", {"op": "volume", "mute": False}, [["unmute", "un-mute"]]),
    ("turn the wifi on", {"op": "wifi", "on": True}, [["wifi", "wi-fi"]]), ("turn off dark mode", {"op": "dark", "on": False}, [["dark", "light"]]), ("resume the music", {"op": "media", "do": "play"}, ["music"]), ("go back to the previous song", {"op": "media", "do": "previous"}, [["previous", "last", "back"]]),
    ("start a 12 minute timer", {"op": "timer", "seconds": 720}, [["12", "twelve"]]), ("stop the timer", {"op": "timer", "cancel": True}, ["timer"]), ("take a screenshot of the window", {"op": "screenshot", "what": "window"}, ["window", ["screenshot", "screen shot"]]),
    ("maximize this window", {"op": "window", "do": "fill"}, ["window"]), ("put the window on the left side", {"op": "window", "do": "left"}, ["window", "left"]), ("open another tab", {"op": "tab", "do": "new"}, ["tab"]), ("go back to the previous tab", {"op": "tab", "do": "previous"}, ["tab"]),
    ("quit Discord", {"op": "app", "do": "quit", "name": "Discord"}, ["discord"]), ("write an email to lena@example.com about the rehearsal", {"op": "mail.draft", "to": "lena@example.com", "subject": ["the rehearsal", "rehearsal"]}, ["lena@example.com", "rehearsal"]),
]
SEEDS_D: list[tuple[str, dict, list]] = [
    ("remind me to defrost the soup tomorrow at 5 pm", {"op": "reminder.add", "title": "defrost the soup", "due": "2027-05-12T17:00"}, ["soup", "tomorrow", ["5", "five"]]),
    ("remind me on Monday at 8 am to send the invoice", {"op": "reminder.add", "title": "send the invoice", "due": "2027-05-17T08:00"}, ["invoice", "monday", ["8", "eight"]]),
    ("remind me in 20 minutes to check the laundry", {"op": "reminder.add", "title": "check the laundry", "due": "2027-05-11T13:25"}, ["laundry", ["20", "twenty"]]),
    ("add book a hotel to my reminders", {"op": "reminder.add", "title": "book a hotel", "due": ""}, ["hotel"]), ("mark book a hotel as done in my reminders", {"op": "reminder.done", "title": "book a hotel"}, ["hotel"]),
    ("move the reminder about the invoice to Thursday at noon", {"op": "reminder.move", "title": "the invoice", "due": "2027-05-13T12:00"}, ["invoice", "thursday", ["noon", "12", "midday"]]),
    ("put yoga in my calendar on Tuesday at 6 pm", {"op": "event.add", "title": "yoga", "start": "2027-05-18T18:00"}, ["yoga", "tuesday", ["6", "six"], ["calendar", "schedule", "agenda"]]),
    ("schedule a meeting with Karim tomorrow at 2 pm", {"op": "event.add", "title": "meeting with Karim", "start": "2027-05-12T14:00"}, ["karim", "tomorrow", ["2", "two"]]),
    ("move the yoga class to Wednesday at 7 pm", {"op": "event.move", "title": "yoga class", "start": "2027-05-12T19:00"}, ["yoga", "wednesday", ["7", "seven"]]),
    ("make a note that the locker number is 214", {"op": "note.add", "text": "the locker number is 214"}, ["locker", "214"]), ("rename draft.txt to final speech", {"op": "file.rename", "what": "draft.txt", "to": "final speech"}, ["draft.txt", "final speech"]),
    ("move recipe.pdf to my downloads folder", {"op": "file.move", "what": "recipe.pdf", "to": "Downloads"}, ["recipe.pdf", "downloads"]), ("copy logo.png to my pictures", {"op": "file.copy", "what": "logo.png", "to": "Pictures"}, ["logo.png", "pictures", ["copy", "duplicate"]]),
    ("make a new folder called Garden on my desktop", {"op": "file.folder", "name": "Garden", "folder": "Desktop"}, ["garden", "desktop", "folder"]), ("throw old-list.txt in the trash", {"op": "file.trash", "what": "old-list.txt"}, ["old-list.txt"]),
    ("find the file passport.jpg", {"op": "file.find", "what": "passport.jpg"}, ["passport.jpg"]), ("open report.pages", {"op": "file.open", "what": "report.pages"}, ["report.pages"]),
    ("make it louder", {"op": "volume", "by": "+"}, [["loud", "volume", "sound"]]), ("set the volume to 75 percent", {"op": "volume", "to": 75}, [["75", "seventy"]]), ("mute the computer", {"op": "volume", "mute": True}, [["mute", "silen"]]),
    ("switch the wifi off", {"op": "wifi", "on": False}, [["wifi", "wi-fi"]]), ("turn on dark mode", {"op": "dark", "on": True}, ["dark"]), ("stop the music", {"op": "media", "do": "pause"}, ["music"]), ("skip this song", {"op": "media", "do": "next"}, [["skip", "next"]]),
    ("set a 40 minute timer", {"op": "timer", "seconds": 2400}, [["40", "forty"]]), ("cancel my timer", {"op": "timer", "cancel": True}, ["timer"]), ("take a screenshot of the screen", {"op": "screenshot", "what": "screen"}, [["screenshot", "screen shot"]]),
    ("minimize the window", {"op": "window", "do": "minimise"}, ["window"]), ("move the window to the right half", {"op": "window", "do": "right"}, ["window", "right"]), ("close this tab", {"op": "tab", "do": "close"}, ["tab"]), ("open a new tab", {"op": "tab", "do": "new"}, ["new", "tab"]),
    ("quit Zoom", {"op": "app", "do": "quit", "name": "Zoom"}, ["zoom"]), ("draft an email to karim@example.com about the budget", {"op": "mail.draft", "to": "karim@example.com", "subject": ["the budget", "budget"]}, ["karim@example.com", "budget"]),
]
FREE_TEXT = ("title", "text", "subject", "body")
WANTED = {said: words for said, _, words in SEEDS + SEEDS_B + SEEDS_C + SEEDS_D}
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
    ap.add_argument("--set", default="a", choices=["a", "b", "c", "d"], help="a to c were tuned on; d is the fresh one, to be measured once")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    asyncio.run(write(a.set) if a.write else measure(a.set, a.fill, a.v))


if __name__ == "__main__":
    main()
