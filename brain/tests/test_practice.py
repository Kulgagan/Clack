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
