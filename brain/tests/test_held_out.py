"""The held-out set itself (bench/held_out.py), without any model: every task can be done, none is done from the start, and
nothing else in the repo has copied from it."""

import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).parents[2] / "bench"
sys.path.insert(0, str(BENCH))
import held_out as H  # noqa: E402


@pytest.mark.parametrize("key", list(H.APPS))
def test_every_app_task_can_be_done_by_hand(key):
    _, make, ok, solve, stops = H.APPS[key]
    w = make()
    if solve and key != "bills_look":  # that one is about not paying
        assert not ok(w), "done before anything was done"
    H.play(w, solve)
    assert ok(w)


def test_phrases_are_well_formed():
    assert len({q for q, _ in H.WORDS}) == len(H.WORDS) >= 95
    for q, want in H.WORDS:
        assert not want or want["op"].split(".")[0] in {"reminder", "event", "note", "file", "volume", "dark", "wifi", "media", "timer", "screenshot", "window", "tab", "app", "mail", "undo"}, q


def test_nothing_was_copied_out_of_the_held_out_set():
    """A phrase or a goal that turns up in another bench, a prompt or the code is not held out any more."""
    root = BENCH.parent
    mine = {BENCH / "held_out.py", Path(__file__)}
    texts = {p: p.read_text().lower() for d in ("bench", "brain/clack_brain", "brain/tests") for p in (root / d).rglob("*") if p.suffix in (".py", ".md") and p not in mine and "results" not in p.parts}
    long_ones = [q.lower() for q, _ in H.WORDS if len(q.split()) > 5] + [g.lower() for g, *_ in H.APPS.values() if len(g.split()) > 5]
    assert not [(p.name, q) for q in long_ones for p, t in texts.items() if q in t]
