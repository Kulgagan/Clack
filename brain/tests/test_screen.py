"""The screen as the act loop reads it (screen_context.py): areas, rows and what is chosen on a busy page, on the screens
of bench/screen_eval.py. Tokens are estimated here; the bench counts them with the model's own tokenizer."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "bench"))
import screen_eval as E  # noqa: E402

from clack_brain import protocol as P  # noqa: E402
from clack_brain.screen_context import ScreenContext, tokens  # noqa: E402


def read(name, **kw):
    goal, r, wants = E.SCREENS[name](**kw)
    s = ScreenContext(goal=goal)
    s.look(r)
    return s, s.full(), r, wants


@pytest.mark.parametrize("name", list(E.SCREENS))
def test_a_busy_screen_is_short_and_says_what_belongs_to_what(name):
    s, text, _, wants = read(name)
    assert E.answers(text, s, wants) == []
    assert sum(tokens(x) for x in text.splitlines()) < 560  # under 600 for real (screen_eval.py)


def test_the_goals_row_is_listed_wherever_it_is():
    s, text, r, _ = read("mail", rows=90)
    assert "Priya Shah" in text and text.count("Archive") >= 8  # the first rows are there too: "the first one" has to mean something


def test_areas_are_not_mixed_and_the_rest_of_the_window_is_known():
    _, text, _, _ = read("mail")
    lines = text.splitlines()
    side = next(i for i, x in enumerate(lines) if x == "Sidebar:")
    rows = [i for i, x in enumerate(lines) if x.startswith("- ")]
    assert max(rows) < side and "Compose" in lines[side + 1] and "Search mail" in text


def test_what_is_behind_a_dialog_is_not_offered():
    s, text, _, _ = read("dialog")
    assert "Tool" not in text and "Document" not in [i.label for i in s.items] and s.find("Tool 3") is None
    assert [i.label for i in s.items if i.kind == "button"] == ["Cancel", "Save"]


def test_a_switch_without_a_name_has_its_rows():
    s, text, _, _ = read("settings")
    hit = s.switch_for("turn on allow when mirroring")
    assert hit is not None and hit[0].state == "off" and hit[0].raw == ""  # raw is what the shell checks: this switch has no name there


def test_a_switch_at_the_end_of_a_line_is_called_what_the_line_says():
    b = E.Build("System Settings", "Wi-Fi")
    b.add("AXStaticText", "Wi-Fi", 260, 100)
    b.add("AXCheckBox", "", 860, 100, 40, 22, value="1", subrole="AXSwitch")
    b.add("AXCheckBox", "", 260, 200, 16, 16, value="0")
    b.add("AXStaticText", "Ask to join networks", 284, 198)
    s = ScreenContext(goal="turn off Wi-Fi")
    s.look(b.r)
    assert s.switch_for("turn off Wi-Fi")[0].state == "on" and [i.label for i in s.items if i.kind == "checkbox"] == ["Ask to join networks"]


def test_a_control_without_a_name_takes_its_hint():
    r = P.ActionResult(request_id="r", app=P.FrontApp(name="Notes", pid=1), elements=[P.AXElement(id=1, role="AXButton", frame=[10, 10, 20, 20], hint="new note"), P.AXElement(id=2, role="AXButton", frame=[50, 10, 20, 20])])
    s = ScreenContext(goal="start a note")
    s.look(r)
    assert [i.line() for i in s.items] == ['#1 button "new note"', '#2 unnamed button (near "new note")']


def test_rows_of_a_page_that_does_not_name_them():
    """The same buttons on every line make rows; cards beside each other, with the same button several times on a line, do not."""
    b = E.Build("Safari", "People")
    for i, n in enumerate(("Mum", "Dr. Lee", "Sam")):
        b.add("AXStaticText", n, 80, 60 + 50 * i)
        b.add("AXButton", "Archive", 700, 60 + 50 * i)
    s = ScreenContext(goal="archive Sam")
    s.look(b.r)
    assert '- #5 "Sam": #6 Archive' in s.full()
    b = E.Build("Safari", "Shop")
    for y in (60, 260):
        for x in (20, 320, 620):
            b.add("AXLink", f"Mug {x}{y}", x, y)
            b.add("AXButton", "Add", x, y + 40)
    s = ScreenContext(goal="buy")
    s.look(b.r)
    assert not any(i.row for i in s.items)


def test_a_row_that_leaves_takes_only_its_own_things_along():
    goal, r, _ = E.mail(rows=6)
    s = ScreenContext(goal=goal)
    s.look(r)
    before = {i.ax_id: i.n for i in s.items if i.ax_id}
    s.full()
    row = 2
    r2 = r.model_copy(update={"elements": [e.model_copy(update={"frame": [e.frame[0], e.frame[1] - (29 if e.row > row else 0), *e.frame[2:]]}) for e in r.elements if e.row != row],
                              "screen_text": []})
    r1 = r.model_copy(update={"screen_text": []})
    s.look(r1)
    s.look(r2)
    same = [i for i in s.items if i.ax_id and i.row and i.label not in ("", "checkbox")]
    assert sum(before[i.ax_id] == i.n for i in same) > 0.7 * len(same)  # the others keep their numbers although they moved up
    assert s.changes().startswith("Gone:") or "Gone:" in s.changes()


def test_a_read_that_was_cut_short_says_so_and_loses_nothing():
    goal, r, _ = E.settings()
    s = ScreenContext(goal=goal)
    s.look(r)
    s.look(r.model_copy(update={"elements": [], "screen_text": [], "cut": "no answer"}))
    assert "did not answer in time" in s.full() and "Gone" not in s.changes()
