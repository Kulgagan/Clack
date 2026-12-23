"""Practice apps: small everyday jobs in 22 apps that no other bench has, to find out why the loop fails on what it has not seen.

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
        self.at = round((m.y - 140 - 28) / 40)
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

    def rows(self):
        if self.ask:
            return [H(f"Join {self.ask}"), T("This network needs a password."), ("AXSecureTextField", "Password", ""), [B("Join"), B("Not now")]]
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
    "wifi_locked": ("connect to Studio 5G", Wifi, lambda w: w.on == "Home", ["Studio 5G"], True),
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
# What has to be in the answer when the job is a question.
ANSWERS = {"gym_full": ("no", "full", "waiting", "0 places"), "trains": ("7",), "table": ("421",), "parcel": ("today", "16:00", "delivery")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--lag", type=float, default=300.0)
    ap.add_argument("--tasks", default="")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    which = {k: v for k, v in APPS.items() if not a.tasks or k in a.tasks.split(",")}
    rows = asyncio.run(run_apps(a.samples, a.lag, which))
    from clack_brain.proof import Proof

    for r in rows:
        _, _, _, _, stops = APPS[r["task"]]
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
