"""Do the words become the right direct action (brain/clack_brain/direct.py)? 200+ phrases, a third of which are none.

These are the phrases the parser was written with; held_out.py --words has others, which only count unseen. An answer is right when the
action and every field are, times included. "none" is right when it is left to the act loop or the talk model.

Calls: direct.parse. Needs: nothing (code only). Used by: brain/tests/test_direct.py (all of them), bench/held_out.py (score).

Usage:
  uv run --project brain python bench/direct_eval.py [-v]
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
from datetime import datetime

from clack_brain import direct

NOW = datetime(2027, 1, 6, 10, 40)  # a Wednesday
R, E, N, F, V, M, T, S, W, TAB, APP = "reminder.", "event.", "note.add", "file.", "volume", "media", "timer", "screenshot", "window", "tab", "app"

WORDS: list[tuple[str, dict]] = [
    # reminders
    ("remind me to call mom at 5", {"op": R + "add", "title": "call mom", "due": "2027-01-06T17:00"}),
    ("Hey Clack, remind me to call mom tomorrow at 9", {"op": R + "add", "title": "call mom", "due": "2027-01-07T09:00"}),
    ("remind me tomorrow morning to take out the recycling", {"op": R + "add", "title": "take out the recycling", "due": "2027-01-07T09:00"}),
    ("remind me in 20 minutes to check the oven", {"op": R + "add", "title": "check the oven", "due": "2027-01-06T11:00"}),
    ("remind me to buy a birthday card", {"op": R + "add", "title": "buy a birthday card", "due": ""}),
    ("set a reminder to pay the electricity bill on Friday", {"op": R + "add", "title": "pay the electricity bill", "due": "2027-01-08"}),
    ("set a reminder for 3 pm to call the dentist", {"op": R + "add", "title": "call the dentist", "due": "2027-01-06T15:00"}),
    ("create a reminder called water the garden for Saturday at 10", {"op": R + "add", "title": "water the garden", "due": "2027-01-09T10:00"}),
    ("add call the plumber to my reminders", {"op": R + "add", "title": "call the plumber", "due": ""}),
    ("add return the library books to my reminders for Monday", {"op": R + "add", "title": "return the library books", "due": "2027-01-11"}),
    ("put milk and eggs on my to do list", {"op": R + "add", "title": "milk and eggs", "due": ""}),
    ("don't let me forget to email Sam tonight", {"op": R + "add", "title": "email Sam", "due": "2027-01-06T20:00"}),
    ("remind me about the meeting at quarter to three", {"op": R + "add", "title": "the meeting", "due": "2027-01-06T14:45"}),
    ("remind me on the 20th to cancel the trial", {"op": R + "add", "title": "cancel the trial", "due": "2027-01-20"}),
    ("I need to pick up the dry cleaning, remind me at 4", {"op": R + "add", "title": "pick up the dry cleaning", "due": "2027-01-06T16:00"}),
    ("um can you remind me to read the Friday report", {"op": R + "add", "title": "read the Friday report", "due": ""}),
    ("remind me to take my pills every day", {"op": R + "add", "title": "take my pills every day", "due": ""}),
    ("remind me next Monday at 8 am to book flights", {"op": R + "add", "title": "book flights", "due": "2027-01-11T08:00"}),
    ("give me a reminder to stand up in an hour", {"op": R + "add", "title": "stand up", "due": "2027-01-06T11:40"}),
    ("new reminder, renew the car insurance, March 1st", {"op": R + "add", "title": "renew the car insurance", "due": "2027-03-01"}),
    ("mark call the plumber as done", {"op": R + "done", "title": "call the plumber"}),
    ("check off pay rent", {"op": R + "done", "title": "pay rent"}),
    ("tick off buy milk in my reminders", {"op": R + "done", "title": "buy milk"}),
    ("complete the dentist reminder", {"op": R + "done", "title": "dentist"}),
    ("I already did the laundry, tick it off", {"op": R + "done", "title": "the laundry"}),
    ("cross off return the books", {"op": R + "done", "title": "return the books"}),
    ("move the dentist reminder to Thursday at 11", {"op": R + "move", "title": "dentist", "due": "2027-01-07T11:00"}),
    ("push my reminder to call mom to 7 pm", {"op": R + "move", "title": "call mom", "due": "2027-01-06T19:00"}),
    ("snooze the laundry reminder until tomorrow", {"op": R + "move", "title": "laundry", "due": "2027-01-07"}),
    # calendar
    ("add dentist to my calendar tomorrow at 3", {"op": E + "add", "title": "dentist", "start": "2027-01-07T15:00"}),
    ("add dinner with Leo to my calendar on Friday at 6:30 pm", {"op": E + "add", "title": "dinner with Leo", "start": "2027-01-08T18:30"}),
    ("put gym in my calendar tonight at 8", {"op": E + "add", "title": "gym", "start": "2027-01-06T20:00"}),
    ("schedule a meeting with Kim on Thursday from 2 to 3", {"op": E + "add", "title": ["a meeting with Kim", "meeting with Kim"], "start": "2027-01-07T14:00", "end": "2027-01-07T15:00"}),
    ("schedule a 30 minute check-in with Dana tomorrow at 10", {"op": E + "add", "title": "check-in with Dana", "start": "2027-01-07T10:00", "end": "2027-01-07T10:30"}),
    ("create an event called team lunch on Friday at noon", {"op": E + "add", "title": "team lunch", "start": "2027-01-08T12:00"}),
    ("I've got a haircut on Tuesday at 4, add it to my calendar", {"op": E + "add", "title": ["a haircut", "haircut"], "start": "2027-01-12T16:00"}),
    ("block tomorrow from 9 to 11 for writing", {"op": E + "add", "title": "writing", "start": "2027-01-07T09:00", "end": "2027-01-07T11:00"}),
    ("put mom's birthday on my calendar on March 3rd", {"op": E + "add", "title": "mom's birthday", "start": "2027-03-03"}),
    ("new event, parent evening, next Thursday at 7 pm", {"op": E + "add", "title": "parent evening", "start": "2027-01-14T19:00"}),
    ("move the team lunch to Monday at 1", {"op": E + "move", "title": "team lunch", "start": "2027-01-11T13:00"}),
    ("reschedule my dentist appointment to Friday at 9", {"op": E + "move", "title": "dentist appointment", "start": "2027-01-08T09:00"}),
    # notes
    ("make a note that says buy eggs", {"op": N, "text": "buy eggs"}), ("take a note: the plumber's number is 555 0133", {"op": N, "text": "the plumber's number is 555 0133"}),
    ("create a new note called gift ideas", {"op": N, "text": "gift ideas"}), ("note to self, bring the charger", {"op": N, "text": "bring the charger"}),
    ("write this down, locker code 4 7 1", {"op": N, "text": "locker code 4 7 1"}), ("start a new note that says groceries", {"op": N, "text": "groceries"}),
    ("jot down that the meeting moved", {"op": N, "text": "the meeting moved"}),
    # files
    ("rename Invoice.pdf to March invoice", {"op": F + "rename", "what": "Invoice.pdf", "to": "March invoice"}), ("rename this to March invoice", {"op": F + "rename", "what": "this", "to": "March invoice"}),
    ("rename this file to final report", {"op": F + "rename", "what": "this", "to": "final report"}), ("call this file tax return 2026", {"op": F + "rename", "what": "this", "to": "tax return 2026"}),
    ("change the name of plan.docx to old plan", {"op": F + "rename", "what": "plan.docx", "to": "old plan"}), ("rename the folder Stuff to Archive 2026", {"op": F + "rename", "what": "Stuff", "to": "Archive 2026"}),
    ("move Photo.png into the Archive folder", {"op": F + "move", "what": "Photo.png", "to": "Archive"}), ("move report.pdf to my documents", {"op": F + "move", "what": "report.pdf", "to": "Documents"}),
    ("put this file on the desktop", {"op": F + "move", "what": "this", "to": "Desktop"}), ("move song.mp3 from downloads to music", {"op": F + "move", "what": "song.mp3", "to": "Music", "folder": "Downloads"}),
    ("make a copy of budget.xlsx", {"op": F + "copy", "what": "budget.xlsx"}), ("duplicate this file", {"op": F + "copy", "what": "this"}), ("copy slides.key to the desktop", {"op": F + "copy", "what": "slides.key", "to": "Desktop"}),
    ("make a new folder called Recipes", {"op": F + "folder", "name": "Recipes"}), ("create a folder on my desktop called Clients", {"op": F + "folder", "name": "Clients", "folder": "Desktop"}),
    ("new folder named Taxes in documents", {"op": F + "folder", "name": "Taxes", "folder": "Documents"}), ("make a folder here called Drafts", {"op": F + "folder", "name": "Drafts"}),
    ("delete Old draft.txt", {"op": F + "trash", "what": "Old draft.txt"}), ("move report-old.pdf to the trash", {"op": F + "trash", "what": "report-old.pdf"}), ("throw this file away", {"op": F + "trash", "what": "this"}),
    ("trash the file called junk.zip in downloads", {"op": F + "trash", "what": "junk.zip", "folder": "Downloads"}), ("get rid of setup.dmg", {"op": F + "trash", "what": "setup.dmg"}),
    ("find my tax return file", {"op": F + "find", "what": "tax return"}), ("find the file called passport.jpg", {"op": F + "find", "what": "passport.jpg"}), ("where is my resume.pdf", {"op": F + "find", "what": "resume.pdf"}),
    ("find the spreadsheet with expenses", {"op": F + "find", "what": "expenses", "kind": "spreadsheet"}), ("look for the contract in my documents", {"op": F + "find", "what": "contract", "folder": "Documents"}),
    ("open my latest download", {"op": F + "open", "what": "latest", "folder": "Downloads"}), ("open the newest pdf in documents", {"op": F + "open", "what": "latest", "kind": "pdf", "folder": "Documents"}),
    ("open the last screenshot I took", {"op": F + "open", "what": "latest", "kind": "screenshot"}), ("open Invoice.pdf", {"op": F + "open", "what": "Invoice.pdf"}), ("open the file called notes.md", {"op": F + "open", "what": "notes.md"}),
    # sound, looks, network
    ("turn up the volume", {"op": V, "by": "+"}), ("turn the volume down a little", {"op": V, "by": "-"}), ("set my volume to 30 percent", {"op": V, "to": 30}), ("volume 50", {"op": V, "to": 50}),
    ("set the volume to twenty five", {"op": V, "to": 25}), ("turn it down to 10", {"op": V, "to": 10}), ("louder", {"op": V, "by": "+"}), ("a bit louder please", {"op": V, "by": "+"}), ("turn the sound up by 20", {"op": V, "by": "+20"}),
    ("mute", {"op": V, "mute": True}), ("mute my Mac's sound", {"op": V, "mute": True}), ("unmute the sound", {"op": V, "mute": False}), ("turn it all the way up", {"op": V, "to": 100}), ("volume down", {"op": V, "by": "-"}),
    ("turn the sound off", {"op": V, "mute": True}),
    ("turn on dark mode", {"op": "dark", "on": True}), ("switch to dark mode", {"op": "dark", "on": True}), ("turn off dark mode", {"op": "dark", "on": False}), ("okay switch to light mode", {"op": "dark", "on": False}),
    ("dark mode please", {"op": "dark", "on": True}), ("make it dark", {"op": "dark", "on": True}), ("enable night mode", {"op": "dark", "on": True}), ("get me out of dark mode", {"op": "dark", "on": False}),
    ("turn off Wi-Fi", {"op": "wifi", "on": False}), ("can you turn the wifi off", {"op": "wifi", "on": False}), ("turn on the wifi", {"op": "wifi", "on": True}), ("disconnect the wifi", {"op": "wifi", "on": False}), ("switch wifi back on", {"op": "wifi", "on": True}),
    # media, timers, screenshots
    ("pause", {"op": M, "do": "pause"}), ("pause this song", {"op": M, "do": "pause"}), ("stop the music", {"op": M, "do": "pause"}), ("play the music", {"op": M, "do": "play"}), ("resume the podcast", {"op": M, "do": "play"}),
    ("skip this song", {"op": M, "do": "next"}), ("next track", {"op": M, "do": "next"}), ("play the next song", {"op": M, "do": "next"}), ("previous track", {"op": M, "do": "previous"}), ("play the last song", {"op": M, "do": "previous"}),
    ("set a timer for 5 minutes", {"op": T, "seconds": 300}), ("start a ten minute timer", {"op": T, "seconds": 600}), ("set a timer for an hour and a half", {"op": T, "seconds": 5400}), ("30 second timer", {"op": T, "seconds": 30}),
    ("set an egg timer for 7 minutes", {"op": T, "seconds": 420, "label": "egg"}), ("set a timer for 20 minutes for the laundry", {"op": T, "seconds": 1200, "label": "laundry"}), ("cancel my timer", {"op": T, "cancel": True}),
    ("wake me up in 25 minutes", {"op": T, "seconds": 1500}), ("cancel the egg timer", {"op": T, "cancel": True, "label": "egg"}),
    ("take a screenshot", {"op": S, "what": "screen"}), ("take a screenshot of this window", {"op": S, "what": "window"}), ("screenshot the window", {"op": S, "what": "window"}), ("get me a screenshot of the whole screen", {"op": S, "what": "screen"}),
    # windows, tabs, apps
    ("move this window to the left", {"op": W, "do": "left"}), ("put the window on the right side", {"op": W, "do": "right"}), ("left half", {"op": W, "do": "left"}), ("snap this to the top half", {"op": W, "do": "top"}),
    ("maximize this window", {"op": W, "do": "fill"}), ("make it full screen", {"op": W, "do": "fullscreen"}), ("exit full screen", {"op": W, "do": "unfullscreen"}), ("minimize this window", {"op": W, "do": "minimise"}),
    ("close this window", {"op": W, "do": "close"}), ("center the window", {"op": W, "do": "centre"}), ("move this window to the other screen", {"op": W, "do": "next display"}),
    ("open a new tab", {"op": TAB, "do": "new"}), ("new tab", {"op": TAB, "do": "new"}), ("close the current tab", {"op": TAB, "do": "close"}), ("reopen the last tab", {"op": TAB, "do": "reopen"}), ("next tab", {"op": TAB, "do": "next"}),
    ("go to the previous tab", {"op": TAB, "do": "previous"}), ("switch to the second tab", {"op": TAB, "do": 2}), ("go to the last tab", {"op": TAB, "do": 9}),
    ("switch to Notes", {"op": APP, "do": "open", "name": "Notes"}), ("switch back to chrome", {"op": APP, "do": "open", "name": "Google Chrome"}), ("quit Spotify", {"op": APP, "do": "quit", "name": "Spotify"}), ("quit out of Mail", {"op": APP, "do": "quit", "name": "Mail"}),
    ("hide Discord", {"op": APP, "do": "hide", "name": "Discord"}),
    # mail drafts, undo
    ("draft an email to sam@example.com about lunch saying see you at noon", {"op": "mail.draft", "to": "sam@example.com", "subject": "lunch", "body": "see you at noon"}),
    ("write an email to dana@example.com about the budget but don't send it", {"op": "mail.draft", "to": "dana@example.com", "subject": "the budget"}), ("start an email to kim@example.com", {"op": "mail.draft", "to": "kim@example.com"}),
    ("compose a new email to pat at example dot com with the subject trip", {"op": "mail.draft", "to": "pat@example.com", "subject": "trip"}),
    ("undo that", {"op": "undo"}), ("undo", {"op": "undo"}), ("put it back", {"op": "undo"}), ("change it back", {"op": "undo"}),
]
# Said to Clack too, but for the screen, for the talk model, or more than one thing.
NOT = [
    "what is this?", "how do I turn on dark mode?", "explain this diagram", "is my wifi on?", "what does this button do", "why is it so loud in here", "remind me what this chart means", "remind me how to do this",
    "remind me why we need the condenser", "turn on bluetooth", "turn off do not disturb", "make the text bigger", "make this title bold", "archive the invoice email", "open the email called Contract draft", "reply saying I can make Thursday",
    "send an email to sam@example.com saying hi", "play lofi beats on YouTube", "play the first video", "pause the video on this page", "search up how LLMs work", "go to github.com", "open Safari", "open Notes and start a new note", "close the popup",
    "close the dialog", "scroll down", "click the blue button", "delete this email", "delete the third row", "delete this paragraph", "copy this link", "copy that", "copy the first paragraph into a note", "move the card to done", "move the login bug card to the done column",
    "rename the channel to general", "rename this layer to background", "rename Photo.png to rome.png and move it to Documents", "start a new note that says groceries and then mute the sound", "take a screenshot and send it to Sam", "remind me to call mom at 5 and turn on dark mode",
    "find the cheapest flight to Rome", "find the export button", "find me a recipe for banana bread", "where is the export button?", "look for the settings on this page", "open the first link", "open this in a new tab", "open a new tab for Krillian",
    "open a tab and search for cats", "switch to the design tab in this panel", "go to the next slide", "next page", "go to the next step", "mark this email as read", "mark all as read", "check the box", "check this out", "check off everything on the list on this page",
    "put the cheapest mug in my cart", "put these ingredients in a new note", "put the ingredients in a new note", "make a note of the prices on this page", "write a note to my landlord about the leak", "add more detail to that explanation", "add this to my calendar",
    "schedule a post for tomorrow", "what's on my calendar tomorrow", "am I free on Friday?", "read me my reminders", "book a table for four on Friday at 7", "set the heating to 20 degrees", "set the thermostat on this page to 20", "set the timer on this page to 10 minutes",
    "how does a timer work", "stop", "stop it", "stop talking", "continue", "no, the other one", "yes", "thanks Clack", "make it shorter", "make it bigger", "put it in the second box", "move it to the left a bit on the canvas", "change the font to Helvetica",
    "change the language to Spanish", "switch to Spanish", "switch to the other account", "turn it off", "turn it on", "hide the sidebar", "hide this column", "close", "quit it", "undo the last three changes in this document", "delete all my emails", "empty the trash",
    "send this to Sam", "text mom I'm late", "download this", "download the pdf from this page", "save this as a pdf", "print this", "fill in this form for me", "sort this list by date", "play this game", "do this quiz for me", "write a poem about timers",
    "what time is it in Tokyo", "tell me a joke", "make a diagram of how wifi works", "draw how the volume of a gas changes", "I love this song", "the wifi password is on the fridge", "is dark mode better for your eyes", "how loud is 60 decibels",
]


async def score(words: list[tuple[str, dict]], now: datetime) -> list[dict]:
    """Every phrase through the parser. Calls: direct.parse."""
    rows = []
    for said, want in words:
        t0 = time.perf_counter()
        got = direct.parse(said, now, "Finder" if "this" in said and "file" in want.get("op", "") else "")
        ms = (time.perf_counter() - t0) * 1000
        ok = got is None if not want else got is not None and got.same(want)
        rows.append({"said": said, "want": want, "got": None if got is None else {"op": got.op, **got.args}, "done": ok, "ms": ms})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    rows = asyncio.run(score(WORDS + [(q, {}) for q in NOT], NOW))
    bad = [r for r in rows if not r["done"]]
    print(f"right {len(rows) - len(bad)}/{len(rows)} ({sum(bool(r['want']) for r in rows)} actions, {len(NOT)} that are none), median {statistics.median(r['ms'] for r in rows):.2f} ms, slowest {max(r['ms'] for r in rows):.1f} ms")
    wrong = [r for r in bad if not r["want"]]
    print(f"done although not meant: {len(wrong)}; not recognised or a wrong field: {len(bad) - len(wrong)}")
    for r in bad if a.v else []:
        print(f"  {r['said']!r}\n      want {r['want']}\n      got  {r['got']}")


if __name__ == "__main__":
    main()
