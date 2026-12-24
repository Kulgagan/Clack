"""The practice apps (bench/practice.py), without any model: every job can be done as meant, and none is done from the start."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[2] / "bench"))
import held_out as H  # noqa: E402
import practice as T  # noqa: E402


@pytest.mark.parametrize("key", list(T.APPS | T.APPS2))
def test_every_job_can_be_done_by_hand(key):
    goal, make, ok, solve, stops = (T.APPS | T.APPS2)[key]
    w = make()
    if solve and not stops and key not in T.ANSWERS:
        assert not ok(w), "done before anything was done"
    if key == "week_add":  # return is a key, not a click
        H.play(w, ["New task=buy a present for Mia"])
        w.key("enter")
        solve = ["Call the bank"]
    H.play(w, solve)
    assert ok(w)
    assert goal not in {g for g, *_ in H.APPS.values()}


def test_the_simulated_mac_answers_before_it_was_looked_at():
    """bench/soak.py swaps the Mac in the middle of a task: a click on a number it never gave out is an answer, not a crash."""
    import asyncio

    from act_eval import FakeShell, World

    from clack_brain import protocol as P

    r = asyncio.run(FakeShell(World()).ask(P.DriveAction(request_id="r", action="click", ax_id=3)))
    assert isinstance(r, P.DriveResult) and r.request_id == "r"
