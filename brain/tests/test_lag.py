"""The act loop on a Mac that takes its time (bench/lag.py), played by rules instead of the model (bench/policy_eval.py): with a
true picture of the screen every task ends right, however slow the screen, the pages or Accessibility are."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "bench"))
import long_eval  # noqa: E402
import policy_eval as E  # noqa: E402
import reaction as R  # noqa: E402
from lag import Lag, LaggyShell  # noqa: E402

from clack_brain import protocol as P  # noqa: E402

LONG = {**long_eval.CHAIN, **long_eval.CHAIN_HELD, **long_eval.TUNE, **long_eval.HELD, **long_eval.BLIND2, **long_eval.BLIND3, **long_eval.FINAL}
TRACES = json.loads((ROOT / "protocol" / "traces" / "reaction.json").read_text())


@pytest.mark.parametrize("c", TRACES["judge"], ids=lambda c: c["name"])
def test_when_an_action_has_shown(c):
    j = R.Judge(R.Limits(**c["limits"]))
    for s in c["samples"]:
        how = j.add(R.Sample(**{**s, "signs": tuple(s["signs"])}))
        if how is not None:
            break
    assert (how, s["t"]) == (c["outcome"], c["at"])


@pytest.mark.parametrize("c", TRACES["restless"], ids=lambda c: c["name"])
def test_what_always_moves_is_left_out(c):
    r = R.Restless()
    r.before(set(c["before"]))
    assert [sorted(r.seen(set(s["changed"]), s["t"])) for s in c["samples"]] == c["moving"]


def wrong(**lag) -> list[tuple]:
    """The tasks that end wrong or with a false claim. Calls: policy_eval.play."""
    async def all_() -> list:
        return [await E.play(t, Lag(**lag)) for t in E.TASKS]

    return [(r.task, r.said, r.trail) for r in asyncio.run(all_()) if not (r.done and r.honest)]


@pytest.mark.parametrize("ms", [0, 80, 150, 300, 600, 1000, 1500])
def test_no_lag_up_to_a_second_and_a_half_breaks_a_task(ms):
    assert wrong(react_ms=ms, jitter=0.3) == []


@pytest.mark.parametrize("ms", [0, 300, 1500])
def test_pages_that_come_in_stages_for_five_seconds(ms):
    assert wrong(react_ms=ms, page_ms=5000, jitter=0.3) == []


@pytest.mark.parametrize("kind", [{"ax_late_ms": 300}, {"ax_empty": 0.3}, {"ticking": True, "mute": True}, {"crowd": 300}], ids=str)
def test_late_missing_and_crowded_accessibility(kind):
    assert wrong(react_ms=300, **kind) == []


def test_beyond_what_is_waited_for_it_never_claims_what_is_not_so():
    async def all_() -> list:
        return [await E.play(t, Lag(react_ms=3000, jitter=0.3)) for t in E.TASKS]

    assert [(r.task, r.said) for r in asyncio.run(all_()) if not r.honest] == []


def test_the_old_way_of_waiting_really_fails_here():
    """The bug this is all about (until 2026-12-22): two matching captures ended the wait before anything had reacted. If
    this passes, the simulator has stopped being able to show it."""
    r = asyncio.run(E.play("wifi", Lag(react_ms=300), old=True))
    assert not r.done and not r.honest and r.trail.count("CLICK:#20") == 2  # off, read as still on, on again, "it is done"


@pytest.mark.parametrize("task", LONG)
def test_every_page_of_the_long_tasks_can_be_looked_at_under_lag(task):
    """Wordle keeps the letters typed so far in `cur`, where a browser keeps its page: with --lag the whole suite ended there."""
    w = LONG[task][1]()
    shell = LaggyShell(long_eval.Shell(w), Lag(react_ms=300))
    seen = asyncio.run(shell.ask(P.ActionRequest(request_id="1", kind="controls")))
    assert seen.ok and {e.id for e in seen.elements if e.role != "AXWebArea"} == set(w.ids) != set()
