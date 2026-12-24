"""What worked before is done again without the model (routines.py, ActLoop._replay): what is kept, what never is, and who takes over."""

from __future__ import annotations

import asyncio
import json

import pytest
from test_act import Conv, Model, Shell, el, look, went

from clack_brain import protocol as P
from clack_brain import act, routines
from clack_brain.llm.engine import GenParams
from clack_brain.routines import Routines, Step

LIST = [el(1, "AXButton", "Archive"), el(2, "AXButton", "Settings", y=140), el(3, "AXCheckBox", "Sounds", y=200, value="0")]
PAGE = [el(4, "AXButton", "Back"), el(5, "AXCheckBox", "Badges", y=200, value="0")]
DONE = [el(4, "AXButton", "Back"), el(5, "AXCheckBox", "Badges", y=200, value="1")]


def play(goal, steps, screens, keep, **kw):
    said = []
    shell, model = Shell(screens, **kw), Model(steps)

    async def say(text, soft=False):
        said.append(text)

    async def send(m):
        pass

    loop = act.ActLoop(goal=goal, requests=shell, send=send, say=say, stopped=lambda: False, display_id=1, routines=keep)
    asyncio.run(loop.run(model, Conv(), None, GenParams()))
    return loop, shell, model, said


def screens():
    return [went("", *LIST), went("changed", *PAGE), went("confirmed", *DONE)]


GOAL, WAY = "switch the badges on in the settings", ["[CLICK:#2]", "[CLICK:#5]", "[DONE:Badges are on.]"]


def test_the_second_time_needs_no_model_and_does_the_same(tmp_path):
    keep = Routines(tmp_path / "routines.json")
    _, first, model, said = play(GOAL, WAY, screens(), keep)
    assert len(model.frags) == 3 and said[-1] == "Badges are on."
    again = Routines(tmp_path / "routines.json")  # after a restart
    _, second, model, said = play(f"Clack, {GOAL} please", [], screens(), again)
    assert not model.frags and [(d.action, d.label) for d in second.did] == [(d.action, d.label) for d in first.did] and said[-1] == "Badges are on."
    assert next(iter(again.all.values())).worked == 2


def test_the_file_can_be_read_and_holds_no_places(tmp_path):
    keep = Routines(tmp_path / "routines.json")
    play(GOAL, WAY, screens(), keep)
    r = json.loads((tmp_path / "routines.json").read_text())[0]
    assert r["goal"] == GOAL and [(s["do"], s["name"], s["kind"], s["state"]) for s in r["steps"]] == [("CLICK", "Settings", "button", ""), ("CLICK", "Badges", "checkbox", "off")]
    assert not any(k in s for s in r["steps"] for k in ("x", "y", "frame", "ax_id"))


def test_at_the_first_difference_the_model_goes_on_from_there_and_the_way_is_forgotten(tmp_path):
    keep = Routines(tmp_path / "routines.json")
    play(GOAL, WAY, screens(), keep)
    renamed = went("changed", el(4, "AXButton", "Back"), el(6, "AXCheckBox", "Show badges", y=200, value="0"))
    on = went("confirmed", el(4, "AXButton", "Back"), el(6, "AXCheckBox", "Show badges", y=200, value="1"))
    loop, shell, model, said = play(GOAL, ["[CLICK:#5]", "[DONE:Badges are on.]"], [went("", *LIST), renamed, on], keep)
    assert [d.label for d in shell.did] == ["Settings", "Show badges"] and "Done so far: " in model.frags[0].messages[0].content and not loop.failed
    assert [s.name for s in keep.find(GOAL, "Notes").steps] == ["Settings", "Show badges"]  # and the new way is kept


def test_a_switch_that_is_already_right_is_not_switched_back(tmp_path):
    keep = Routines(tmp_path / "routines.json")
    play(GOAL, WAY, screens(), keep)
    loop, shell, model, _ = play(GOAL, ["[DONE:They are already on.]"], [went("", *LIST), went("changed", *DONE)], keep)
    assert [d.label for d in shell.did] == ["Settings"]


def test_a_remembered_way_still_asks_every_time(tmp_path):
    before, after = [el(1, "AXButton", "Delete the draft"), el(2, "AXButton", "Close", y=200)], [el(2, "AXButton", "Close", y=200)]
    keep, goal = Routines(tmp_path / "routines.json"), "delete the draft"
    _, shell, *_ = play(goal, ["[CLICK:#1]", "[DONE:The draft is deleted.]"], [went("", *before), went("changed", *after)], keep)
    assert len(shell.asked) == 1 and keep.find(goal, "Notes") is not None
    loop, shell, model, said = play(goal, [], [went("", *before), went("changed", *after)], keep, answer="deny")
    assert len(shell.asked) == 1 and not shell.did and said[-1] == "Okay, I won't." and not model.frags


@pytest.mark.parametrize("goal", ["open the first one", "archive this", "play the newest episode", "delete all of them", "show me today's list", "turn it up", "click next"])
def test_words_that_mean_something_else_next_time_are_not_kept(goal):
    assert not routines.lasting(goal)


def test_nothing_that_was_typed_and_no_name_from_the_screen_is_kept(tmp_path):
    keep = Routines(tmp_path / "routines.json")
    assert not keep.learn("write to Sam about lunch", "Mail", [Step("CLICK", name="New Message", kind="button"), None], "Written.", [])
    assert not keep.learn("open the mail about the flat", "Mail", [Step("CLICK", name="Dr. Shah: your results", kind="cell")], "It is open.", [])
    assert not keep.learn("archive the mail about the flat", "Mail", [Step("CLICK", name="Archive", kind="button", near="Dr. Shah: your results")], "Archived.", [])
    assert keep.learn("open the mail from Priya about the flat", "Mail", [Step("CLICK", name="Priya: the flat", kind="cell")], "It is open.", [])
    assert "Shah" not in (tmp_path / "routines.json").read_text()
    # In the loop: a task with a typed text leaves nothing.
    s = [look([el(1, "AXTextField", "Name")], "Notes", "Notes", focused=P.FocusInfo(role="AXTextField", frame=[220, 100, 160, 20])), went("confirmed", el(1, "AXTextField", "Name", value="hunter2"))]
    play("call the list hunter2", ["[TYPE:hunter2]", "[DONE:It is called hunter2.]"], s, keep)
    assert "hunter2" not in (tmp_path / "routines.json").read_text()


def test_a_damaged_file_and_a_full_disk_only_lose_the_head_start(tmp_path, monkeypatch):
    f = tmp_path / "routines.json"
    f.write_text('[{"goal": 3')
    keep = Routines(f)
    assert not keep.all and (tmp_path / "routines.json.damaged").exists()

    def full(path, text):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(routines.files, "write_text", full)
    assert keep.learn("switch the badges on", "Notes", [Step("CLICK", name="Badges", kind="checkbox")], "On.", [])


def test_only_so_many_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(routines, "MOST", 3)
    keep = Routines(tmp_path / "routines.json")
    for n in range(5):
        keep.learn(f"switch thing{n} on", "Notes", [Step("CLICK", name="On", kind="button")], "On.", [])
    assert len(keep.all) == 3 and keep.find("switch thing4 on", "Notes") and not keep.find("switch thing0 on", "Notes")
