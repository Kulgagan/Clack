"""Reading the screen while the user is still speaking (turn.TurnOrchestrator._read_ahead): what is read, when not, and that a
paused screenshot is always let go."""

from __future__ import annotations

import asyncio
import types

from test_act import el, look, went
from test_actions import Brain

from clack_brain import act
from clack_brain import protocol as P
from clack_brain.llm.engine import GenParams
from clack_brain.turn import PEEK_MS, Turn, TurnOrchestrator

SCREEN = look([el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="0")], "Notes", "Notes")


class Engine:
    """Notes what it is given to read. Calls: nothing."""

    def __init__(self):
        self.read, self.stopped = [], 0

    async def rollback(self, conv, mark):
        self.read.append("back to the start")

    async def prefill_ahead(self, conv, parts, after_mark=False):
        assert after_mark
        self.read.append(parts[0].text)

    async def cancel(self, conv):
        self.stopped += 1


def turn(words, screen=SCREEN, prefilling=True):
    begin = P.TurnBegin(turn_id="t", mode="talk", display=P.TurnDisplay(id=1, size_pt=[1000, 800]),
                        frontmost_app=P.FrontApp(name="Notes", bundle_id="com.apple.Notes", pid=4), window_title="Notes")
    b = Brain()
    o = TurnOrchestrator(b)
    o.conv_engine, o.conv, o.act_engine, o.act_conv, o.act_base = Engine(), object(), Engine(), object(), object()
    asked = []

    async def ask(msg, timeout=8.0):
        asked.append(msg)
        return screen

    async def ready():
        return None

    b.requests.ask, o.ensure_act = ask, ready
    t = Turn(id="t", mode="talk", begin=begin)

    async def peek():
        return words

    t.stt = types.SimpleNamespace(peek=peek, vad=types.SimpleNamespace(speech_ms=1300.0), cancel=lambda: None)
    t.prefilling, o.turn = prefilling, t
    return o, t, asked


def test_the_screen_is_read_while_an_order_is_being_spoken():
    async def go():
        o, t, asked = turn("click the sync box and")
        await o._read_ahead(t)
        assert len(asked) == 1 and asked[0].kind == "controls"
        assert t.ahead is not None and o.act_engine.read == ["back to the start", t.ahead[1]] and '#2 checkbox "Sync" (off)' in t.ahead[1] and "Goal" not in t.ahead[1]
        assert o.conv_engine.stopped == 1 and not t.hold.is_set() and t.peeks == len(PEEK_MS)  # the picture waits
    asyncio.run(go())


def test_a_question_keeps_its_picture_and_nothing_is_read():
    async def go():
        for words in ("what is this box for and", "how do I click the", "so I", ""):
            o, t, asked = turn(words)
            await o._read_ahead(t)
            assert not asked and t.ahead is None and t.hold is None and not o.conv_engine.stopped, words
    asyncio.run(go())


def test_what_needs_no_model_or_another_app_reads_nothing_but_frees_the_gpu():
    async def go():
        for words in ("set the volume to thirty", "open Safari and look up"):
            o, t, asked = turn(words)
            await o._read_ahead(t)
            assert not asked and t.ahead is None and t.hold is not None, words
    asyncio.run(go())


def test_the_picture_is_let_go_however_the_turn_ends():
    async def go():
        o, t, _ = turn("click the sync box and")
        await o._read_ahead(t)
        await o._abandon(t)
        assert t.hold.is_set()

        o, t, _ = turn("click the sync box and")
        await o._read_ahead(t)

        async def broken(t):
            raise RuntimeError("x")

        o._reply = broken
        await o._run_reply(t)
        assert t.hold.is_set() and t.finished
    asyncio.run(go())


def test_an_order_that_turns_out_to_be_a_question_gets_its_picture(monkeypatch):
    async def go():
        o, t, _ = turn("click the sync box and")
        await o._read_ahead(t)
        t.transcript, t.actions = "click the sync box and what happens then?", types.SimpleNamespace(doing=False)

        async def talk(text, engine):
            return "talk"

        monkeypatch.setattr("clack_brain.turn.intent.route", talk)
        await o._route(t)
        assert t.hold.is_set() and not t.skip_screen
    asyncio.run(go())


def test_a_shell_that_does_not_answer_costs_only_the_head_start():
    async def go():
        o, t, _ = turn("click the sync box and", P.ActionResult(request_id="x", ok=False, error="timeout"))
        await o._read_ahead(t)
        assert t.ahead is None
    asyncio.run(go())


# ------------------------------------------------------------------ and then the task goes on from it
class Model:
    def __init__(self, steps):
        self.steps, self.frags = list(steps), []

    async def generate(self, conv, frag, params):
        self.frags.append(frag)
        yield " " + self.steps.pop(0)

    async def rollback(self, conv, mark):
        pass


def play(goal, screens, ahead):
    from test_act import Conv, Shell

    shell, model, said = Shell(screens), Model(["[ASK:what now?]"]), []

    async def say(text, soft=False):
        said.append(text)

    async def send(m):
        pass

    loop = act.ActLoop(goal=goal, requests=shell, send=send, say=say, stopped=lambda: False, display_id=1)
    text = ""
    if ahead is not None:
        text = ahead_text(loop, ahead)
    asyncio.run(loop.run(model, Conv(), None, GenParams()))
    return model.frags[0].messages[0].content, text


def ahead_text(loop, res):
    loop.screen.look(res)
    loop.ahead = loop.screen.scene()
    return loop.ahead


def test_the_first_message_begins_with_what_was_read_ahead_word_for_word():
    """Only then does the model's cache still hold it."""
    first, text = play("click sync", [SCREEN], SCREEN)
    assert first.startswith(text + "\nGoal: click sync")


def test_what_changed_since_is_added_behind_it():
    first, text = play("click sync", [went("", el(1, "AXButton", "Blue"), el(2, "AXCheckBox", "Sync", y=200, value="1"))], SCREEN)
    assert first.startswith(text + "\nSince then: ") and '#2 checkbox "Sync" (on)' in first and first.index("Since then") < first.index("Goal: ")


def test_another_window_since_then_is_read_anew():
    other = look([el(5, "AXButton", "Pay")], "Safari", "Shop")
    first, text = play("click pay", [other], SCREEN)
    assert not first.startswith(text) and '"Pay"' in first and "Since then" not in first and "Sync" not in first


def test_what_the_goal_names_and_the_list_left_out_is_added_after_the_goal():
    many = look([el(i, "AXButton", f"Tool number {i}", y=20 * i) for i in range(1, 150)] + [el(200, "AXStaticText", "Fig jam recipe", y=3100)], "Notes", "Notes")
    first, text = play("open the fig jam one", [many], many)
    assert "Fig jam" not in text and first.startswith(text) and "Also on this screen:" in first and "Fig jam recipe" in first[len(text):]
