"""What the act loop reads about a busy screen: how many tokens, and is it still clear what belongs to what?

Five screens as the shell sends them (Accessibility elements with their areas and rows, and the text Vision read), from 20
to 900 things. For each: tokens of the full description with the model's own tokenizer, and questions a reader of the
text alone must be able to answer ("which number archives Priya's email about the lease?"). No model runs.

Calls: screen_context.ScreenContext, transformers' tokenizer (from the model folder). Needs: ~/models/Qwen3.5-9B-mlx-4bit.
Used by: brain/tests/test_screen.py (the screens), by hand.

Usage:
  uv run --project brain python bench/screen_eval.py [-v]
"""

from __future__ import annotations

import argparse
import random
import re
from pathlib import Path

from clack_brain import protocol as P
from clack_brain.screen_context import ScreenContext

SENDERS = ["Noah Reed", "Landlord Co", "Mum", "Dr. Lee", "Daily Deals", "Ana Costa", "Library", "Garden Club", "GitHub", "Team Calendar"]
SUBJECTS = ["Re: apartment lease", "Lunch on Sunday?", "Your appointment", "50% off shoes", "Sprint review moved", "Photos from Porto", "Book due soon", "Spring planting", "[clack] Build failed", "Welcome aboard"]


class Build:
    """Puts a screen together element by element. Calls: protocol."""

    def __init__(self, app: str, title: str, window=(0, 30, 1440, 900)):
        self.r = P.ActionResult(request_id="s", app=P.FrontApp(name=app, pid=7, bundle_id="test." + app), window_title=title, window_frame=list(window), display_id=1)
        self.n, self.row = 0, 0

    def add(self, role: str, name: str, x: float, y: float, w: float = 120, h: float = 20, area: int = 0, row: int = 0, value: str = "", ocr: bool = True, **kw) -> int:
        """An element, and the text on it as Vision would read it. Calls: nothing."""
        self.n += 1
        extra = {k: v for k, v in {"area": area, "row": row}.items() if k in P.AXElement.model_fields}
        self.r.elements.append(P.AXElement(id=self.n, role=role, title=name if role != "AXStaticText" else "", value=value or (name if role == "AXStaticText" else ""), frame=[x, y, w, h], **extra, **kw))
        if ocr and name and role not in ("AXWebArea",):
            self.r.screen_text.append(P.ScreenTextItem(text=name, frame=[x + 2, y + 2, min(w, 8 * len(name)), h - 4]))
        return self.n

    def area(self, kind: str, frame, name: str = "") -> int:
        """A part of the window; its number for add(). Calls: nothing."""
        if not hasattr(P, "ScreenArea"):
            return 0
        self.r.areas.append(P.ScreenArea(kind=kind, name=name, frame=list(frame)))
        return len(self.r.areas)

    def next_row(self) -> int:
        self.row += 1
        return self.row


def mail(rows: int = 25) -> tuple[str, P.ActionResult, list]:
    """A web mailbox: 12 folders, a toolbar, rows of sender, subject, time and four buttons, two without a name."""
    b, rng = Build("Google Chrome", "Inbox (25) - Mail"), random.Random(3)
    b.add("AXTextField", "Address and search bar", 200, 60, 900, 28, value="mail.example/inbox")
    b.add("AXWebArea", "Inbox", 0, 110, 1440, 820)
    bar, side, main = b.area("toolbar", (0, 110, 1440, 60)), b.area("sidebar", (0, 170, 220, 760)), b.area("main", (220, 170, 1220, 760))
    b.add("AXTextField", "Search mail", 260, 120, 500, 32, bar)
    for i, n in enumerate(("Support", "Settings", "Apps", "Account")):
        b.add("AXButton", n, 1100 + 80 * i, 124, 60, 24, bar, ocr=False)
    b.add("AXButton", "Compose", 20, 180, 120, 40, side)
    for i, n in enumerate(("Inbox", "Starred", "Snoozed", "Sent", "Drafts", "All mail", "Spam", "Trash", "Work", "Family", "Receipts", "Travel")):
        b.add("AXLink", n, 20, 236 + 32 * i, 160, 24, side)
    priya = min(13, rows - 1)
    for i in range(rows):
        y, r = 180 + 29 * i, b.next_row()
        who, what = ("Priya Shah", "Re: apartment lease") if i == priya else (rng.choice(SENDERS), rng.choice(SUBJECTS))
        b.add("AXCheckBox", "", 232, y, 18, 18, main, r, "0")
        b.add("AXButton", "", 256, y, 18, 18, main, r)
        b.add("AXStaticText", who, 290, y, 150, 20, main, r)
        b.add("AXLink", what, 460, y, 560, 20, main, r)
        b.add("AXStaticText", f"{9 + i % 9}:{(i * 13) % 60:02d}", 1040, y, 50, 20, main, r)
        b.add("AXButton", "Archive", 1120, y, 60, 20, main, r, ocr=False)
        b.add("AXButton", "Delete", 1190, y, 60, 20, main, r, ocr=False)
    archive = next(e.id for e in b.r.elements if e.title == "Archive" and e.frame[1] == 180 + 29 * priya)
    return "archive Priya's email about the lease", b.r, [("Archive", archive, ("Priya Shah", "apartment lease"))]


def shop() -> tuple[str, P.ActionResult, list]:
    """Product cards in a grid: name over price over buttons, five in a line."""
    b = Build("Safari", "Mugs - Corner Shop")
    b.add("AXWebArea", "Mugs", 0, 110, 1440, 820)
    bar, side, main = b.area("toolbar", (0, 110, 1440, 60)), b.area("sidebar", (0, 170, 220, 760)), b.area("main", (220, 170, 1220, 760))
    b.add("AXLink", "Cart: 0 items", 1200, 124, 120, 24, bar)
    for i, n in enumerate(("Price", "Under $10", "$10 to $20", "Colour", "Blue", "Red", "Green")):
        b.add("AXCheckBox" if i not in (0, 3) else "AXStaticText", n, 20, 190 + 30 * i, 140, 22, side, value="0" if i not in (0, 3) else "")
    goods = [(f"{c} {k}", p) for (c, k), p in zip([(c, k) for k in ("mug, large", "mug, small", "travel mug", "plate") for c in ("Blue", "Red", "Green", "White", "Black")], (14, 6, 12, 8, 16, 9, 7, 7, 8, 10, 19, 21, 18, 22, 20, 5, 5, 6, 4, 7))]
    for i, (n, p) in enumerate(goods):
        x, y, r = 250 + 235 * (i % 5), 190 + 180 * (i // 5), b.next_row()
        b.add("AXLink", n, x, y, 200, 22, main, r)
        b.add("AXStaticText", f"${p}.00", x, y + 30, 60, 20, main, r)
        b.add("AXStaticText", f"{3 + i % 3}.{i % 10} stars", x + 80, y + 30, 80, 20, main, r)
        b.add("AXButton", "Add to cart", x, y + 62, 100, 28, main, r)
        b.add("AXButton", "Buy now", x + 110, y + 62, 80, 28, main, r)
    add = [e.id for e in b.r.elements if e.title == "Add to cart"][5]
    return "put the small blue mug in my cart", b.r, [("Add to cart", add, ("Blue mug, small", "$9"))]


def dialog() -> tuple[str, P.ActionResult, list]:
    """A sheet over a document: only the sheet can be used."""
    b = Build("TextEdit", "Untitled")
    main, sheet = b.area("main", (0, 60, 1440, 870)), b.area("dialog", (420, 60, 600, 260), "Save")
    for i in range(12):
        b.add("AXButton", f"Tool {i}", 20 + 60 * i, 40, 50, 20)
    b.add("AXTextArea", "Document", 0, 70, 1440, 850, main, value="Dear Ana, thank you", ocr=False)
    b.add("AXTextField", "Save As:", 520, 90, 300, 24, sheet, value="Untitled", ocr=False)
    b.add("AXPopUpButton", "Where:", 520, 130, 300, 24, sheet, value="Documents", ocr=False)
    b.add("AXButton", "Cancel", 780, 270, 90, 28, sheet)
    b.add("AXButton", "Save", 890, 270, 90, 28, sheet)
    return "save this as letter", b.r, [("Save", b.n, ("Save",))]


def settings() -> tuple[str, P.ActionResult, list]:
    """Rows of a name and a switch that has none itself."""
    b = Build("System Settings", "Notifications")
    side, main = b.area("sidebar", (0, 30, 230, 900)), b.area("main", (230, 30, 700, 900))
    for i, n in enumerate(("Wi-Fi", "Bluetooth", "Network", "Battery", "General", "Accessibility", "Appearance", "Control Center", "Desktop & Dock", "Displays", "Notifications", "Sound", "Focus")):
        b.add("AXStaticText", n, 40, 90 + 32 * i, 150, 20, side, b.next_row())
    for i, n in enumerate(("Show previews", "Allow when locked", "Allow when mirroring", "Summarise notifications", "Play sound")):
        r = b.next_row()
        b.add("AXStaticText", n, 260, 100 + 44 * i, 200, 20, main, r)
        b.add("AXCheckBox", "", 860, 100 + 44 * i, 40, 22, main, r, "1" if i % 2 else "0", subrole="AXSwitch")
    return "turn on allow when mirroring", b.r, [("Allow when mirroring", 13 + 6, ("off",))]


def catalogue(n: int = 900) -> tuple[str, P.ActionResult, list]:
    """A very long page: one of 900 links."""
    b = Build("Google Chrome", "Parts")
    b.add("AXWebArea", "Parts", 0, 110, 1440, 820)
    main = b.area("main", (0, 110, 1440, 820))
    for i in range(n):
        b.add("AXLink", f"Part {i + 1}", 20 + 90 * (i % 15), 120 + 13 * (i // 15), 80, 12, main, b.next_row(), ocr=False)
    return "open part 412", b.r, [("Part 412", 413, ())]


SCREENS = {"mail": mail, "shop": shop, "dialog": dialog, "settings": settings, "catalogue": catalogue}


def answers(text: str, s: ScreenContext, wants: list) -> list[str]:
    """What a reader could not find out: the wanted control has to be listed by number, and on its own line (or the lines
    that say what it is near) the words that tell it from its lookalikes. Calls: nothing."""
    bad = []
    for label, ax_id, clues in wants:
        item = next((i for i in s.items if i.ax_id == ax_id), None)
        if item is None:
            bad.append(f"{label}: not among the items")
            continue
        line = next((x for x in text.splitlines() if re.search(rf"#{item.n}\b", x)), "")
        if not line:
            bad.append(f"{label}: #{item.n} is not listed")
        bad += [f"{label}: its line does not say {c!r}: {line[:120]}" for c in clues if line and c.lower() not in line.lower()]
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(Path("~/models/Qwen3.5-9B-mlx-4bit").expanduser()))
    print(f"{'screen':10} {'things':>6} {'tokens':>6}  can it be told what belongs to what?")
    for name, make in SCREENS.items():
        goal, r, wants = make()
        s = ScreenContext(goal=goal)
        s.look(r)
        text = s.full()
        bad = answers(text, s, wants)
        print(f"{name:10} {len(r.elements):6} {len(tok.encode(text)):6}  {'yes' if not bad else 'NO: ' + '; '.join(bad)}")
        if a.v:
            print("\n".join("    " + x for x in text.splitlines()))


if __name__ == "__main__":
    main()
