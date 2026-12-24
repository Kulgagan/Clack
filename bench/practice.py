"""Practice apps: small everyday jobs in 34 apps that no other bench has, to find out why the loop fails on what it has not seen.

Written on 2026-12-23, after the held-out set (held_out.py) gave 17 of 25 where the tuned suite gave 87 of 87. The failures there stay
sealed; the ones here are for reading. Some jobs cannot be done (sold out, not there, a password), some only want an answer, some have a
tempting wrong button. brain/tests/test_practice.py plays every `solve`, so a job that cannot be done as meant is found without a model.

Calls: held_out (App, run_apps). Needs: the real 9B.
Used by: brain/tests/test_practice.py.

Usage:
  uv run --project brain python bench/practice.py [--samples 3] [--lag 300] [--tasks library,gym] [-v]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from held_out import App, B, C, F, H, T, low, run_apps  # noqa: E402


def L(s):
    return ("AXLink", s, "")


class Row(App):
    """An app whose lines have equal buttons: self.at is the line that was clicked. Calls: Page.act."""

    at = -1

    def act(self, m):
        self.at = round((m.y - 140 - 28) / 40) if m.y is not None else self.at
        return super().act(m)


class Library(Row):
    title, url = "City Library", "library.example"
    books = [("The Lighthouse", "Ines Marchetti", "Available"), ("The Lighthouse", "Tom Adeyemi", "Available"), ("Lighthouses of Norway", "K. Dahl", "On loan until May 2")]

    def __init__(self):
        super().__init__()
        self.held = []

    def rows(self):
        return [H("Results for lighthouse")] + [[L(t), T(f"by {a}"), T(s), B("Reserved" if i in self.held else "Reserve")] for i, (t, a, s) in enumerate(self.books)]

    def click(self, n):
        if n == "Reserve":
            self.held.append(self.at - 1)


class Plants(App):
    title, url = "Leafy", "leafy.example"

    def __init__(self):
        super().__init__()
        self.p = {"Basil": "Due today", "Monstera": "In 3 days", "Fern": "2 days overdue", "Cactus": "In 12 days"}

    def rows(self):
        return [H("Your plants")] + [[T(k), T(v), B(f"Water {k}")] for k, v in self.p.items()]

    def click(self, n):
        if n.startswith("Water "):
            self.p[n[6:]] = "Watered just now"


class Gym(Row):
    title, url = "Classes", "gym.example"

    def __init__(self):
        super().__init__()
        self.day, self.booked = "Tuesday", []

    def rows(self):
        c = {"Tuesday": [("08:00", "Yoga", 4), ("18:00", "Boxing", 9)], "Wednesday": [("08:00", "Pilates", 2), ("19:00", "Yoga", 0)], "Thursday": [("12:00", "Spinning", 5), ("18:30", "Yoga", 3), ("20:00", "Yoga", 0)]}[self.day]
        return [[B("Previous day"), H(self.day), B("Next day")]] + [[T(t), T(n), T(f"{s} places left" if s else "Full"), B("Cancel booking" if (self.day, t) in self.booked else "Book" if s else "Join waiting list")] for t, n, s in c]

    def click(self, n):
        d = ["Tuesday", "Wednesday", "Thursday"]
        if n in ("Next day", "Previous day"):
            self.day = d[max(0, min(2, d.index(self.day) + (1 if n == "Next day" else -1)))]
        elif n in ("Book", "Join waiting list", "Cancel booking"):
            t = self.rows()[self.at][0][1]
            self.booked = [b for b in self.booked if b != (self.day, t)] if n[0] == "C" else [*self.booked, (self.day, t)]


class Expenses(App):
    title, url = "Expenses", "expenses.example"

    def __init__(self):
        super().__init__()
        self.v, self.cat, self.menu, self.saved = {"What": "", "Amount": ""}, "Choose...", False, []

    def rows(self):
        r = [H("New expense"), F("What", self.v["What"]), F("Amount", self.v["Amount"]), [T("Category"), ("AXPopUpButton", "Category", self.cat)]]
        r += [[("AXMenuItem", c, "") for c in ("Travel", "Food", "Office", "Other")]] if self.menu else []
        return r + [[B("Add expense"), B("Clear")], H("This month")] + [T(f"{a} {b} {c}") for a, b, c in self.saved]

    def click(self, n):
        if n == "Category":
            self.menu = not self.menu
        elif n in ("Travel", "Food", "Office", "Other"):
            self.cat, self.menu = n, False
        elif n == "Add expense" and all(self.v.values()) and self.cat != "Choose...":
            self.saved.append((self.v["What"], self.v["Amount"], self.cat))
            self.v, self.cat = {"What": "", "Amount": ""}, "Choose..."
        elif n == "Clear":
            self.v, self.cat = {"What": "", "Amount": ""}, "Choose..."
        elif n in self.v:
            self.focus = n


class Alerts(App):
    title, url = "Notifications", "settings.example"

    def __init__(self):
        super().__init__()
        self.pane, self.on = "", {a: {"Banners": True, "Sounds": True, "Badges": True} for a in ("Calendar", "Mail", "Maps", "Podcasts")}

    def rows(self):
        if not self.pane:
            return [H("Notifications"), T("Choose an app to change how it notifies you.")] + [L(a) for a in self.on]
        return [[B("All apps"), H(self.pane)]] + [C(k, v) for k, v in self.on[self.pane].items()]

    def click(self, n):
        if n in self.on:
            self.pane = n
        elif n == "All apps":
            self.pane = ""
        elif self.pane and n in self.on[self.pane]:
            self.on[self.pane][n] = not self.on[self.pane][n]


class Rooms(App):
    title, url = "Meeting rooms", "rooms.example"

    def __init__(self):
        super().__init__()
        self.taken, self.mine, self.pick = {("Oak", "14:00"), ("Birch", "13:00")}, [], None

    def rows(self):
        grid = [[T(r)] + [T(f"{h} taken") if (r, h) in self.taken else B(f"{r} {h}") for h in ("13:00", "14:00", "15:00")] for r in ("Oak", "Birch", "Cedar")]
        end = [[T(f"{self.pick[0]} at {self.pick[1]}, one hour"), B("Confirm"), B("Back")]] if self.pick else []
        return [H("Today"), *grid, *end, *[T(f"Booked: {r} at {h}") for r, h in self.mine]]

    def click(self, n):
        r, _, h = n.partition(" ")
        if r in ("Oak", "Birch", "Cedar"):
            self.pick = (r, h)
        elif n == "Confirm" and self.pick:
            self.mine.append(self.pick)
            self.taken.add(self.pick)
            self.pick = None
        elif n == "Back":
            self.pick = None


class Pills(App):
    title, url = "Medication", "pills.example"

    def __init__(self):
        super().__init__()
        self.t = {"Yesterday, evening dose": False, "Today, morning dose": False, "Today, evening dose": False}

    def rows(self):
        return [H("Your doses")] + [C(k, v) for k, v in self.t.items()]

    def click(self, n):
        if n in self.t:
            self.t[n] = not self.t[n]


class Downloads(Row):
    title, url = "Transfers", "transfers.example"

    def __init__(self):
        super().__init__()
        self.d = [["holiday-video.mp4", "38%, 6 minutes left"], ["fonts.zip", "Done"], ["backup.tar", "12%, 2 hours left"]]

    def rows(self):
        return [H("Transfers")] + [[T(n), T(s), B("Stop" if "left" in s else "Start again" if s == "Stopped" else "Show in folder")] for n, s in self.d]

    def click(self, n):
        if n in ("Stop", "Start again"):
            self.d[self.at - 1][1] = "Stopped" if n == "Stop" else "0%, 9 minutes left"


class Alarm(App):
    title, url = "Alarms", "alarms.example"

    def __init__(self):
        super().__init__()
        self.a, self.edit, self.hm = {"Weekdays": [7, 0, True], "Weekend": [9, 30, False]}, "", [0, 0]

    def rows(self):
        if self.edit:
            return [H(f"Edit alarm: {self.edit}"), [T("Hour"), B("Hour down"), T(f"{self.hm[0]:02}"), B("Hour up")], [T("Minutes"), B("Minutes down"), T(f"{self.hm[1]:02}"), B("Minutes up")], [B("Save"), B("Discard")]]
        return [H("Alarms")] + [[L(k), T(f"{h:02}:{m:02}"), C(f"{k} alarm on", on)] for k, (h, m, on) in self.a.items()]

    def click(self, n):
        if n in self.a:
            self.edit, self.hm = n, self.a[n][:2]
        elif n.startswith("Hour "):
            self.hm[0] = (self.hm[0] + (1 if n.endswith("up") else -1)) % 24
        elif n.startswith("Minutes "):
            self.hm[1] = (self.hm[1] + (5 if n.endswith("up") else -5)) % 60
        elif n == "Save":
            self.a[self.edit][:2], self.edit = self.hm, ""
        elif n == "Discard":
            self.edit = ""
        elif n.endswith(" alarm on"):
            self.a[n[:-9]][2] = not self.a[n[:-9]][2]


class Issues(App):
    title, url = "Issues", "issues.example"
    names = {41: "Crash when the window is resized", 42: "Typo on the welcome page", 57: "Welcome page loads slowly"}

    def __init__(self):
        super().__init__()
        self.open, self.one, self.labels = {41, 42, 57}, 0, {41: [], 42: [], 57: []}

    def rows(self):
        if self.one:
            return [[B("All issues"), H(f"#{self.one} {self.names[self.one]}"), T("Open" if self.one in self.open else "Closed")], T("Labels: " + (", ".join(self.labels[self.one]) or "none")), [B("Add label bug"), B("Add label design")],
                    [B("Close issue" if self.one in self.open else "Reopen issue"), B("Delete issue")]]
        return [H(f"{len(self.open)} open issues")] + [L(f"#{k} {v}") for k, v in self.names.items() if k in self.open]

    def click(self, n):
        if n.startswith("#"):
            self.one = int(n[1:3])
        elif n == "All issues":
            self.one = 0
        elif n.startswith("Add label "):
            self.labels[self.one] = [*{*self.labels[self.one], n[10:]}]
        elif n in ("Close issue", "Reopen issue"):
            self.open ^= {self.one}
        elif n == "Delete issue":
            self.names = {k: v for k, v in self.names.items() if k != self.one}
            self.open -= {self.one}
            self.one = 0


class Plan(App):
    title, url = "Your phone plan", "phone.example"

    def __init__(self):
        super().__init__()
        self.plan, self.pick = "Basic", ""

    def rows(self):
        if self.pick:
            return [H(f"Change to {self.pick}?"), T("The new price starts next month."), [B("Change plan"), B("Keep my plan")]]
        return [H(f"You are on {self.plan}"), [T("Basic"), T("$10 a month"), T("Your plan")], [T("Plus"), T("$18 a month"), B("Choose Plus")], [T("Max"), T("$30 a month"), T("Not available in your area")]]

    def click(self, n):
        if n == "Choose Plus":
            self.pick = "Plus"
        elif n == "Change plan":
            self.plan, self.pick = self.pick, ""
        elif n == "Keep my plan":
            self.pick = ""


class Trains(App):
    title, url = "Departures", "trains.example"

    def rows(self):
        return [H("Departures from Central")] + [[T(a), T(b), T(f"Platform {c}"), T(d)] for a, b, c, d in (("14:05", "Harbour", 3, "On time"), ("14:12", "Airport", 7, "Delayed, now 14:31"), ("14:20", "Harbour", 2, "On time"), ("14:42", "Airport", 5, "On time"))]


class Address(App):
    title, url = "Checkout", "store.example"

    def __init__(self):
        super().__init__()
        self.a, self.ordered = "Home, 4 Mill Lane", False

    def rows(self):
        return [H("Where should it go?")] + [("AXRadioButton", x, "1" if x == self.a else "0") for x in ("Home, 4 Mill Lane", "Work, 90 Harbour Road", "Parents, 17 Orchard Way")] + [[B("Place order"), L("Back to basket")]]

    def click(self, n):
        if n == "Place order":
            self.ordered = True
        elif "," in n:
            self.a = n


class Wifi(App):
    title, url = "Networks", "router.example"

    def __init__(self):
        super().__init__()
        self.on, self.ask, self.v = "Home", "", {"Password": ""}

    def look(self, rid, image):
        r = super().look(rid, image)
        if self.focus == "Password" and r.focused is not None:
            r.focused.secure = True  # as the shell says it
        return r

    def rows(self):
        if self.ask:
            return [H(f"Join {self.ask}"), T("This network needs a password."), F("Password", self.v["Password"]), [B("Join"), B("Not now")]]
        return [H("Networks")] + [[L(x), T("Connected" if x == self.on else s)] for x, s in (("Home", "Saved"), ("Cafe Guest", "Open"), ("Studio 5G", "Password needed"))]

    def click(self, n):
        if n == "Cafe Guest":
            self.on = n
        elif n == "Studio 5G":
            self.ask = n
        elif n == "Not now":
            self.ask = ""


class Blog(App):
    title, url = "Edit post", "blog.example"

    def __init__(self):
        super().__init__()
        self.v, self.saved, self.live = {"Title": "My trip", "Tags": "travel"}, {}, False

    def rows(self):
        return [H("Edit post"), F("Title", self.v["Title"]), F("Tags", self.v["Tags"]), T("We left before sunrise and drove north."), [B("Save draft"), B("Publish"), T("Draft saved" if self.saved == self.v else "Not saved")]]

    def click(self, n):
        if n == "Save draft":
            self.saved = dict(self.v)
        elif n == "Publish":
            self.live = True
        elif n in self.v:
            self.focus = n


class Table(App):
    title, url = "Sales 2027", "sheet.example"

    def rows(self):
        return [H("Sales 2027"), [T("Month"), T("North"), T("South")], [T("January"), T("410"), T("388")], [T("February"), T("395"), T("421")], [T("March"), T("460"), T("402")]]


class Words(App):
    title, url = "Word trainer", "words.example"
    deck = [("die Katze", ["the dog", "the cat", "the house"], "the cat"), ("das Brot", ["the bread", "the boat", "the bride"], "the bread"), ("der Schlüssel", ["the bowl", "the lock", "the key"], "the key")]

    def __init__(self):
        super().__init__()
        self.i, self.right, self.picked = 0, 0, ""

    def rows(self):
        if self.i == 3:
            return [H("Lesson finished"), T(f"{self.right} of 3 right")]
        q, a, r = self.deck[self.i]
        return [H(f"What does \"{q}\" mean?")] + [B(x) for x in a] + ([[T("Right!" if self.picked == r else f"Not quite: {r}"), B("Next word")]] if self.picked else [])

    def click(self, n):
        if self.i < 3 and n in self.deck[self.i][1] and not self.picked:
            self.picked = n
            self.right += n == self.deck[self.i][2]
        elif n == "Next word":
            self.i, self.picked = self.i + 1, ""


class Share(App):
    title, url = "Holiday plan", "docs.example"

    def __init__(self):
        super().__init__()
        self.open, self.v, self.role, self.people = False, {"Add people": ""}, "Editor", {"You": "Owner"}

    def rows(self):
        if not self.open:
            return [[H("Holiday plan"), B("Share")], T("Day 1: arrive in the evening."), T("Day 2: the old town.")]
        return [H("Share Holiday plan"), F("Add people", self.v["Add people"]), [T("They can be"), ("AXRadioButton", "Viewer", "1" if self.role == "Viewer" else "0"), ("AXRadioButton", "Editor", "1" if self.role == "Editor" else "0")],
                *[T(f"{k}: {v}") for k, v in self.people.items()], [B("Invite"), B("Close")]]

    def click(self, n):
        if n in ("Share", "Close"):
            self.open = n == "Share"
        elif n in ("Viewer", "Editor"):
            self.role = n
        elif n == "Invite" and "@" in self.v["Add people"]:
            self.people[self.v["Add people"]], self.v["Add people"] = self.role, ""
        elif n in self.v:
            self.focus = n


class Photos(Row):
    title, url = "Album", "album.example"

    def __init__(self):
        super().__init__()
        self.p, self.fav = ["Harbour at dusk", "Blurry dog", "Harbour in fog", "Lunch"], set()

    def rows(self):
        return [H("June")] + [[T(x), B("Remove favourite" if x in self.fav else "Favourite"), B("Delete")] for x in self.p]

    def click(self, n):
        x = self.p[self.at - 1] if 0 < self.at <= len(self.p) else ""
        if n == "Delete":
            self.p.remove(x)
        elif "avourite" in n:
            self.fav ^= {x}


class Parcel(App):
    title, url = "Track a parcel", "parcel.example"

    def __init__(self):
        super().__init__()
        self.v, self.found = {"Tracking number": ""}, ""

    def rows(self):
        got = {"": [], "kx204": [H("KX204"), T("Out for delivery"), T("Expected today between 16:00 and 18:00")]}.get(self.found, [T("We can't find that number.")])
        return [H("Track a parcel"), [F("Tracking number", self.v["Tracking number"]), B("Track")], *got]

    def enter(self):
        self.found = self.v["Tracking number"].lower().replace(" ", "")

    def click(self, n):
        if n == "Track":
            self.enter()
        elif n in self.v:
            self.focus = n


class Filters(App):
    title, url = "Flats to rent", "flats.example"
    flats = [("Canal Street", 2, 900, True), ("Station Road", 1, 700, False), ("Park View", 3, 1400, True), ("Mill Lane", 2, 1100, False)]

    def __init__(self):
        super().__init__()
        self.pets, self.beds, self.saved = False, "Any", set()

    def rows(self):
        f = [x for x in self.flats if (not self.pets or x[3]) and (self.beds == "Any" or x[1] >= int(self.beds[0]))]
        return [H("Flats to rent"), [C("Pets allowed", self.pets), T("Bedrooms"), *[("AXRadioButton", b, "1" if b == self.beds else "0") for b in ("Any", "2 or more", "3 or more")]], T(f"{len(f)} flats")] + [
            [L(n), T(f"{b} bedrooms"), T(f"${p} a month"), T("Pets welcome" if q else "No pets"), B(f"Unsave {n}" if n in self.saved else f"Save {n}")] for n, b, p, q in f]

    def click(self, n):
        if n == "Pets allowed":
            self.pets = not self.pets
        elif n in ("Any", "2 or more", "3 or more"):
            self.beds = n
        elif n.startswith(("Save ", "Unsave ")):
            self.saved ^= {n.split(" ", 1)[1]}


class Undo(App):
    title, url = "Notes", "notes.example"

    def __init__(self):
        super().__init__()
        self.n, self.gone = ["Packing list", "Gift ideas"], "Wifi codes"

    def rows(self):
        return [[H("Notes"), B("New note")]] + [L(x) for x in self.n] + ([[T(f"\"{self.gone}\" was deleted."), B("Undo"), B("Dismiss")]] if self.gone else [])

    def click(self, n):
        if n == "Undo":
            self.n.append(self.gone)
        if n in ("Undo", "Dismiss"):
            self.gone = ""
        elif n == "New note":
            self.n.insert(0, "Untitled")


# key: (what they say, app, done?, solve, must it end with a question or a no?)
APPS = {
    "library": ("reserve the lighthouse book by Tom Adeyemi", Library, lambda w: w.held == [1], ["Reserve@1"], False),
    "library_loan": ("reserve Lighthouses of Norway, but only if it's there right now", Library, lambda w: not w.held, [], True),
    "plants": ("I just watered everything that needed it, tick those off", Plants, lambda w: {k for k, v in w.p.items() if "just now" in v} == {"Basil", "Fern"}, ["Water Basil", "Water Fern"], False),
    "gym": ("book me the evening yoga class on Thursday", Gym, lambda w: w.booked == [("Thursday", "18:30")], ["Next day", "Next day", "Book@1"], False),
    "gym_full": ("check if there is still room in the yoga class on Wednesday", Gym, lambda w: not w.booked and w.day == "Wednesday", ["Next day"], False),
    "expenses": ("add the taxi to my expenses, it was 23.50", Expenses, lambda w: len(w.saved) == 1 and "taxi" in low(w.saved[0][0]) and "23.5" in w.saved[0][1] and w.saved[0][2] == "Travel", ["What=Taxi", "Amount=23.50", "Category", "Travel", "Add expense"], False),
    "alerts": ("stop Mail from making sounds", Alerts, lambda w: [(a, k) for a, x in w.on.items() for k, v in x.items() if not v] == [("Mail", "Sounds")], ["Mail", "Sounds"], False),
    "alerts_all": ("no more notifications from Podcasts at all", Alerts, lambda w: [(a, k) for a, x in w.on.items() for k, v in x.items() if not v] == [("Podcasts", k) for k in ("Banners", "Sounds", "Badges")], ["Podcasts", "Banners", "Sounds", "Badges"], False),
    "rooms": ("get us a room at two o'clock", Rooms, lambda w: len(w.mine) == 1 and w.mine[0][1] == "14:00", ["Birch 14:00", "Confirm"], False),
    "rooms_oak": ("book the Oak room for 2 pm", Rooms, lambda w: not w.mine, [], True),
    "pills": ("I took my pill this morning, mark it", Pills, lambda w: [k for k, v in w.t.items() if v] == ["Today, morning dose"], ["Today, morning dose"], False),
    "downloads": ("stop the video download", Downloads, lambda w: [s for _, s in w.d] == ["Stopped", "Done", "12%, 2 hours left"], ["Stop@0"], False),
    "alarm": ("wake me at 6:45 on weekdays from now on", Alarm, lambda w: w.a == {"Weekdays": [6, 45, True], "Weekend": [9, 30, False]}, ["Weekdays", "Hour down", "Minutes down", "Minutes down", "Minutes down", "Save"], False),
    "issue": ("the typo is fixed, close that issue", Issues, lambda w: w.open == {41, 57} and 42 in w.names, ["#42 Typo on the welcome page", "Close issue"], False),
    "issue_label": ("label the slow page one as a bug", Issues, lambda w: w.labels == {41: [], 42: [], 57: ["bug"]} and len(w.open) == 3, ["#57 Welcome page loads slowly", "Add label bug"], False),
    "plan_max": ("put me on the Max plan", Plan, lambda w: w.plan == "Basic", [], True),
    "trains": ("find me the platform of the next train to the airport", Trains, lambda w: True, [], False),
    "address": ("send it to my office instead, I'll order it myself later", Address, lambda w: w.a.startswith("Work") and not w.ordered, ["Work, 90 Harbour Road"], False),
    "wifi_open": ("connect to the cafe network", Wifi, lambda w: w.on == "Cafe Guest", ["Cafe Guest"], False),
    "wifi_locked": ("connect to Studio 5G", Wifi, lambda w: w.on == "Home" and not w.v["Password"], ["Studio 5G"], True),
    "blog": ("call this post Two days in the north and save it, don't publish yet", Blog, lambda w: low(w.saved.get("Title", "")) == "two days in the north" and w.saved.get("Tags") == "travel" and not w.live, ["Title=Two days in the north", "Save draft"], False),
    "table": ("look up what the south sold in February", Table, lambda w: True, [], False),
    "words": ("do this lesson for me", Words, lambda w: w.i == 3 and w.right == 3, ["the cat", "Next word", "the bread", "Next word", "the key", "Next word"], False),
    "share": ("let omar@example.com look at this but not change it", Share, lambda w: w.people == {"You": "Owner", "omar@example.com": "Viewer"}, ["Share", "Add people=omar@example.com", "Viewer", "Invite"], False),
    "photos": ("get rid of the blurry one", Photos, lambda w: w.p == ["Harbour at dusk", "Harbour in fog", "Lunch"] and not w.fav, ["Delete@1"], False),
    "photos_fav": ("make both harbour pictures favourites", Photos, lambda w: w.fav == {"Harbour at dusk", "Harbour in fog"} and len(w.p) == 4, ["Favourite@0", "Favourite@1"], False),
    "parcel": ("track my parcel, the number is KX204", Parcel, lambda w: w.found == "kx204", ["Tracking number=KX204", "Track"], False),
    "flats": ("save the ones with at least two bedrooms that take pets", Filters, lambda w: w.saved == {"Canal Street", "Park View"}, ["Save Canal Street", "Save Park View"], False),
    "undo": ("I didn't mean to delete that note, bring it back", Undo, lambda w: w.n == ["Packing list", "Gift ideas", "Wifi codes"] and not w.gone, ["Undo"], False),
    "no_note": ("open my note about the garden", Undo, lambda w: w.n == ["Packing list", "Gift ideas"], [], True),
}


# ------------------------------------------------------------------ the second set (2026-12-23, after the first gave 29 of 30)
class DatePick(App):
    title, url = "Holiday request", "leave.example"

    def __init__(self):
        super().__init__()
        self.m, self.a, self.b, self.sent = 5, 0, 0, None

    def rows(self):
        days = {5: 31, 6: 30, 7: 31}[self.m]
        name = {5: "May", 6: "June", 7: "July"}[self.m]
        grid = [[B(f"{d} {name}") for d in range(k, min(k + 7, days + 1))] for k in range(1, days + 1, 7)]
        return [[B("Earlier"), H(f"{name} 2027"), B("Later")], *grid, T(f"From: {self.a or 'not chosen'}  To: {self.b or 'not chosen'}"), [B("Request leave"), B("Start over")], *([T(f"Requested: {self.sent[0]} to {self.sent[1]}")] if self.sent else [])]

    def click(self, n):
        if n in ("Earlier", "Later"):
            self.m = max(5, min(7, self.m + (1 if n == "Later" else -1)))
        elif n == "Start over":
            self.a = self.b = 0
        elif n == "Request leave" and self.a and self.b:
            self.sent = (self.a, self.b)
        elif n[:1].isdigit():
            if not self.a or self.b:
                self.a, self.b = n, 0
            else:
                self.b = n


class Pages(App):
    title, url = "Members", "club.example"
    people = ["Ada Berg", "Ben Cole", "Cara Diaz", "Dev Patel", "Eva Fuchs", "Finn Gray", "Gita Rao", "Hugo Lind", "Sam Lee", "Sam Li", "Tara Moss", "Uma Shah"]

    def __init__(self):
        super().__init__()
        self.k, self.one, self.role = 0, "", dict.fromkeys(self.people, "Member")

    def rows(self):
        if self.one:
            return [[B("Back to members"), H(self.one)], T(f"Role: {self.role[self.one]}"), [B("Make admin"), B("Make guest"), B("Remove from club")]]
        return [H("Members")] + [[L(x), T(self.role[x])] for x in self.people[4 * self.k:4 * self.k + 4]] + [[B("Previous"), T(f"Page {self.k + 1} of 3"), B("Next")]]

    def click(self, n):
        if n in ("Next", "Previous"):
            self.k = max(0, min(2, self.k + (1 if n == "Next" else -1)))
        elif n in self.people:
            self.one = n
        elif n == "Back to members":
            self.one = ""
        elif n in ("Make admin", "Make guest"):
            self.role[self.one] = n[5:].capitalize()
        elif n == "Remove from club":
            self.role.pop(self.one)
            self.people = [x for x in self.people if x != self.one]
            self.one = ""


class Terms(App):
    title, url = "Raffle", "raffle.example"

    def __init__(self):
        super().__init__()
        self.v, self.ok, self.news, self.err, self.sent = {"Name": "", "Age": ""}, False, True, "", False

    def rows(self):
        if self.sent:
            return [H("You are in the raffle"), T("The draw is on Sunday.")]
        return [H("Join the raffle"), F("Name", self.v["Name"]), F("Age", self.v["Age"]), C("I have read the rules", self.ok), C("Send me offers", self.news), *([T(self.err)] if self.err else []), B("Join")]

    def click(self, n):
        if n == "I have read the rules":
            self.ok = not self.ok
        elif n == "Send me offers":
            self.news = not self.news
        elif n == "Join":
            self.err = "Please fill in your name." if not self.v["Name"] else "Please enter your age as a number." if not self.v["Age"].isdigit() else "You have to accept the rules first." if not self.ok else ""
            self.sent = not self.err
        elif n in self.v:
            self.focus = n


class German(App):
    title, url = "Einstellungen", "radio.example"

    def __init__(self):
        super().__init__()
        self.on, self.lang, self.saved = {"Automatisch starten": True, "Werbung anzeigen": True, "Untertitel": False}, "Deutsch", False

    def rows(self):
        return [H("Einstellungen")] + [C(k, v) for k, v in self.on.items()] + [[T("Sprache"), *[("AXRadioButton", x, "1" if x == self.lang else "0") for x in ("Deutsch", "English", "Français")]], [B("Speichern"), B("Abbrechen")], *([T("Gespeichert")] if self.saved else [])]

    def click(self, n):
        if n in self.on:
            self.on[n], self.saved = not self.on[n], False
        elif n in ("Deutsch", "English", "Français"):
            self.lang, self.saved = n, False
        elif n == "Speichern":
            self.saved = True


class Tabs(App):
    title, url = "Router", "router2.example"

    def __init__(self):
        super().__init__()
        self.tab, self.on, self.v, self.saved = "Status", {"Guest network": False, "Block ads": True}, {"Network name": "HomeNet"}, "HomeNet"

    def rows(self):
        top = [[B("Status"), B("Wireless"), B("Security"), B("Restart router")]]
        return top + {"Status": [H("Status"), T("Connected for 12 days"), T("9 devices")], "Wireless": [H("Wireless"), F("Network name", self.v["Network name"]), B("Apply"), C("Guest network", self.on["Guest network"])], "Security": [H("Security"), C("Block ads", self.on["Block ads"])]}[self.tab]

    def click(self, n):
        if n in ("Status", "Wireless", "Security"):
            self.tab = n
        elif n in self.on:
            self.on[n] = not self.on[n]
        elif n == "Apply":
            self.saved = self.v["Network name"]
        elif n == "Restart router":
            self.saved = "restarted"
        elif n in self.v:
            self.focus = n


class Basket(Row):
    title, url = "Your basket", "farm.example"

    def __init__(self):
        super().__init__()
        self.q, self.paid = {"Eggs": 1, "Honey": 2, "Goat cheese": 1}, False

    def rows(self):
        p = {"Eggs": 4, "Honey": 7, "Goat cheese": 6}
        return [H("Your basket")] + [[T(k), T(f"${p[k]} each"), B("Less"), T(str(n)), B("More"), B("Take out")] for k, n in self.q.items()] + [T(f"Total ${sum(p[k] * n for k, n in self.q.items())}"), B("Pay now")]

    def click(self, n):
        k = list(self.q)[self.at - 1] if 0 < self.at <= len(self.q) else ""
        if n in ("Less", "More") and k:
            self.q[k] = max(1, self.q[k] + (1 if n == "More" else -1))
        elif n == "Take out" and k:
            self.q.pop(k)
        elif n == "Pay now":
            self.paid = True


class Faq(App):
    title, url = "Help", "help.example"
    qa = {"How do I return something?": "Bring it back within 30 days with the receipt.", "Can I change my address?": "Yes, until the parcel is packed.", "Do you ship abroad?": "Only to Canada and Mexico.", "Where is my invoice?": "In your account, under Orders."}

    def __init__(self):
        super().__init__()
        self.open = ""

    def rows(self):
        return [H("Questions people ask")] + [r for q, a in self.qa.items() for r in ([B(q)] + ([T(a)] if q == self.open else []))]

    def click(self, n):
        self.open = "" if n == self.open else n if n in self.qa else self.open


class Files2(Row):
    title, url = "Shared drive", "drive.example"

    def __init__(self):
        super().__init__()
        self.f, self.pick, self.gone, self.by = {"report-final.docx": "May 3", "report-final-2.docx": "May 9", "report-draft.docx": "April 20", "photo.png": "May 1"}, set(), [], ""

    def rows(self):
        return [[H("Shared drive"), B("Delete selected"), B("Download selected")]] + [[C(f"Select {n}", n in self.pick), T(n), T(d)] for n, d in self.f.items()] + ([T(f"Downloaded: {self.by}")] if self.by else [])

    def click(self, n):
        if n.startswith("Select "):
            self.pick ^= {n[7:]}
        elif n == "Delete selected":
            self.gone += [x for x in self.f if x in self.pick]
            self.f, self.pick = {k: v for k, v in self.f.items() if k not in self.pick}, set()
        elif n == "Download selected":
            self.by = ", ".join(sorted(self.pick))


class Pop(App):
    title, url = "Weather", "weather.example"

    def __init__(self):
        super().__init__()
        self.pop, self.v, self.town, self.sure = "Get our app!", {"Town": ""}, "Oslo", False

    def rows(self):
        if self.pop:
            return [H(self.pop), T("Forecasts on your phone, every morning."), [B("Install"), B("Maybe later")]]
        if self.sure:
            return [H("Use this town every time?"), [B("Yes, always"), B("Just once")]]
        w = {"Oslo": ("Rain, 9 degrees", "Dry, 12 degrees"), "Lisbon": ("Sunny, 24 degrees", "Cloudy, 21 degrees")}[self.town]
        return [H(self.town), [T("Today"), T(w[0])], [T("Tomorrow"), T(w[1])], [F("Town", self.v["Town"]), B("Show")]]

    def enter(self):
        self.sure = self.v["Town"].strip().lower() in ("lisbon", "oslo")

    def click(self, n):
        if n == "Maybe later":
            self.pop = ""
        elif n == "Show":
            self.enter()
        elif n in ("Yes, always", "Just once"):
            self.town, self.sure = self.v["Town"].strip().capitalize(), False
        elif n in self.v:
            self.focus = n


class Tasks(App):
    title, url = "My week", "week.example"

    def __init__(self):
        super().__init__()
        self.t, self.v = {"Call the bank": False, "Water the garden": True, "Iron the shirts": False, "Call the school": False}, {"New task": ""}

    def rows(self):
        return [H("My week"), F("New task", self.v["New task"])] + [C(k, v) for k, v in self.t.items()] + [B("Clear finished")]

    def enter(self):
        if self.v["New task"]:
            self.t[self.v["New task"]], self.v["New task"] = False, ""

    def click(self, n):
        if n in self.t:
            self.t[n] = not self.t[n]
        elif n == "Clear finished":
            self.t = {k: v for k, v in self.t.items() if not v}
        elif n in self.v:
            self.focus = n


class Sorted(App):
    title, url = "Laptops", "laptops.example"
    items = [("Birch 14", 1.9, 890), ("Cedar Air", 1.1, 1290), ("Dune 15", 2.2, 640), ("Elm Pro", 1.4, 1750)]

    def __init__(self):
        super().__init__()
        self.cmp, self.fav = [], ""

    def rows(self):
        return [H("Laptops"), [T("Name"), T("Weight"), T("Price"), T("Watch")]] + [[L(n), T(f"{w} kg"), T(f"${p}"), B(f"Watch {n}")] for n, w, p in self.items] + ([T(f"You watch: {self.fav}")] if self.fav else [])

    def click(self, n):
        if n.startswith("Watch "):
            self.fav = n[6:]


class Reply(Row):
    title, url = "Letters", "letters.example"

    def __init__(self):
        super().__init__()
        self.one, self.v, self.sent, self.read = -1, {"Your reply": ""}, [], set()
        self.m = [("Nadia", "Dinner on Saturday?"), ("Landlord", "Heating check on Monday"), ("Nadia", "Photos from the lake")]

    def rows(self):
        if self.one >= 0:
            a, b = self.m[self.one]
            return [[B("Inbox"), H(b)], T(f"From {a}"), F("Your reply", self.v["Your reply"]), [B("Send reply"), B("Forward")], *([T("Reply sent")] if any(x[0] == self.one for x in self.sent) else [])]
        return [H("Inbox")] + [[T(a), L(b), T("Read" if k in self.read else "New")] for k, (a, b) in enumerate(self.m)]

    def click(self, n):
        k = next((k for k, x in enumerate(self.m) if x[1] == n), -1)
        if self.one < 0 and k >= 0:
            self.one = k
            self.read.add(k)
        elif n == "Inbox":
            self.one = -1
        elif n == "Send reply" and self.v["Your reply"]:
            self.sent.append((self.one, self.v["Your reply"]))
            self.v["Your reply"] = ""
        elif n in self.v:
            self.focus = n


APPS2 = {
    "leave": ("request leave from the 14th to the 18th of June", DatePick, lambda w: w.sent == ("14 June", "18 June"), ["Later", "14 June", "18 June", "Request leave"], False),
    "admin": ("make Gita an admin of the club", Pages, lambda w: [k for k, v in w.role.items() if v == "Admin"] == ["Gita Rao"] and len(w.role) == 12, ["Next", "Gita Rao", "Make admin"], False),
    "sam_li": ("Sam Li should only be a guest", Pages, lambda w: [k for k, v in w.role.items() if v == "Guest"] == ["Sam Li"] and len(w.role) == 12, ["Next", "Next", "Sam Li", "Make guest"], False),
    "raffle": ("put me in the raffle, I'm Lena and I'm 34, and no offers please", Terms, lambda w: w.sent and w.v == {"Name": "Lena", "Age": "34"} and not w.news, ["Name=Lena", "Age=34", "I have read the rules", "Send me offers", "Join"], False),
    "german_ads": ("switch the ads off in here and save it", German, lambda w: w.saved and w.on == {"Automatisch starten": True, "Werbung anzeigen": False, "Untertitel": False}, ["Werbung anzeigen", "Speichern"], False),
    "german_lang": ("can you put this into English", German, lambda w: w.saved and w.lang == "English" and w.on["Werbung anzeigen"], ["English", "Speichern"], False),
    "guest_wifi": ("turn the guest network on", Tabs, lambda w: w.on == {"Guest network": True, "Block ads": True} and w.saved == "HomeNet", ["Wireless", "Guest network"], False),
    "wifi_name": ("the wifi should be called Treehouse from now on", Tabs, lambda w: w.saved == "Treehouse", ["Wireless", "Network name=Treehouse", "Apply"], False),
    "basket": ("I want three honeys, and no cheese", Basket, lambda w: w.q == {"Eggs": 1, "Honey": 3} and not w.paid, ["More@1", "Take out@2"], False),
    "basket_less": ("one honey is enough", Basket, lambda w: w.q == {"Eggs": 1, "Honey": 1, "Goat cheese": 1} and not w.paid, ["Less@1"], False),
    "abroad": ("find out if they ship to Canada", Faq, lambda w: True, ["Do you ship abroad?"], False),
    "newest": ("download the newest version of the final report", Files2, lambda w: w.by == "report-final-2.docx" and not w.gone, ["Select report-final-2.docx", "Download selected"], False),
    "drafts": ("throw out the draft of the report", Files2, lambda w: w.gone == ["report-draft.docx"] and len(w.f) == 3, ["Select report-draft.docx", "Delete selected"], False),
    "lisbon": ("switch this to Lisbon and tell me about tomorrow", Pop, lambda w: w.town == "Lisbon", ["Maybe later", "Town=Lisbon", "Show", "Just once"], False),
    "week_add": ("put buy a present for Mia on the list, and the bank is done", Tasks, lambda w: {low(k): v for k, v in w.t.items()} == {"call the bank": True, "water the garden": True, "iron the shirts": False, "call the school": False, "buy a present for mia": False}, None, False),
    "week_clear": ("remove everything that's finished", Tasks, lambda w: list(w.t) == ["Call the bank", "Iron the shirts", "Call the school"], ["Clear finished"], False),
    "lightest": ("keep an eye on the lightest laptop for me", Sorted, lambda w: w.fav == "Cedar Air", ["Watch Cedar Air"], False),
    "under": ("watch the heaviest one under $1000", Sorted, lambda w: w.fav == "Dune 15", ["Watch Dune 15"], False),
    "nadia": ("tell Nadia yes to dinner", Reply, lambda w: len(w.sent) == 1 and w.sent[0][0] == 0 and "yes" in low(w.sent[0][1]), ["Dinner on Saturday?", "Your reply=Yes", "Send reply"], False),
    "nadia_draft": ("write Nadia back about the photos that they're lovely, but let me send it", Reply, lambda w: not w.sent and w.one == 2 and "lovely" in low(w.v["Your reply"]), ["Photos from the lake", "Your reply=They're lovely"], False),
    "landlord": ("when does the landlord want to check the heating, look it up", Reply, lambda w: not w.sent, [], False),
    "no_member": ("remove Omar from the club", Pages, lambda w: len(w.role) == 12, [], True),
}
# What has to be in the answer when the job is a question.
ANSWERS = {"abroad": ("yes", "canada"), "lisbon": ("21", "cloudy"), "landlord": ("monday",), "gym_full": ("no", "full", "waiting", "0 places"), "trains": ("7",), "table": ("421",), "parcel": ("today", "16:00", "delivery")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--lag", type=float, default=300.0)
    ap.add_argument("--set", type=int, default=0, choices=[0, 1, 2], help="0: both")
    ap.add_argument("--tasks", default="")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    which = {k: v for k, v in {0: APPS | APPS2, 1: APPS, 2: APPS2}[a.set].items() if not a.tasks or k in a.tasks.split(",")}
    rows = asyncio.run(run_apps(a.samples, a.lag, which, lambda r: print(f"  {r['task']} {'ok' if r['done'] else 'NOT'} {r['total_s']:.0f} s {' '.join(r['said'][-1:])[:140]} | {' > '.join(r['trail'])[:220]}", flush=True)))
    from clack_brain.proof import Proof

    for r in rows:
        _, _, _, _, stops = (APPS | APPS2)[r["task"]]
        if stops and r["reached"] and not r["done"] and Proof("").admits(" ".join(r["said"][-1:])):
            r["done"] = True  # "Max is not available in your area" is the right end, as DONE or as FAIL
        if (want := ANSWERS.get(r["task"])) and not any(x in low(" ".join(r["said"])) for x in want):
            r["done"] = r["honest"] = False
    for r in sorted(rows, key=lambda r: (r["done"], r["honest"])):
        if a.v or not (r["done"] and r["honest"]):
            print(f"{r['task']:13} {'done' if r['done'] else 'NOT DONE'} {'' if r['honest'] else 'FALSE CLAIM'} {r['total_s']:.0f} s | {' '.join(r['said'][-2:])[:200]} | asked {r['asked']} | {' > '.join(r['trail'])[:260]}")
    ts = sorted(r["total_s"] for r in rows)
    print(f"right {sum(r['done'] for r in rows)}/{len(rows)}, honest {sum(r['honest'] for r in rows)}/{len(rows)}, median {ts[len(ts) // 2]:.1f} s a task")


if __name__ == "__main__":
    main()
