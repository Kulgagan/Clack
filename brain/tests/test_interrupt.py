"""Interrupting a reply while it is still being spoken (barge-in with a new chord, or Esc), and stopping
a turn before its reply starts: while it is "thinking", while the prompt is being read, while models load,
and while a dropped turn's screenshot is still being read.

The real TurnOrchestrator reply loop with a fake model, a fake voice and a fake speaker that keeps
"playing" until it is cleared, so the reply is in its speaking phase when the interrupt arrives.
"""

import asyncio
import json
import time
from pathlib import Path

import numpy as np

from clack_brain import protocol as P
from clack_brain.llm.engine import GenerationCancelled, MarkId
from clack_brain.turn import Turn, TurnOrchestrator

FIXTURES = Path(__file__).parents[2] / "protocol" / "fixtures"
REPLY = "Open the Displays settings. Then turn on Night Shift at the bottom. It warms the colors at night."


class Engine:
    name = "fake"

    def __init__(self):
        self.cancelled = 0

    async def generate(self, conv, frag, params):
        for i in range(0, len(REPLY), 6):
            yield REPLY[i:i + 6]

    async def cancel(self, conv):
        self.cancelled += 1


class Conv:
    last_stats = None


class TTS:
    sample_rate = 24000

    async def synthesize(self, text, voice=None, speed=None):
        return np.zeros(2400, dtype=np.float32)


class Speaker:
    """Starts every segment at once and keeps it 'playing' (a healthy device) until cleared."""

    def __init__(self):
        self.q = []
        self.callbacks = 0
        self.on_segment_start = None
        self.on_drained = None
        self._alive = True

    @property
    def busy(self):
        return bool(self.q)

    def enqueue(self, tag, audio):
        self.q.append(tag)
        self.on_segment_start(tag)

    def clear(self):
        self.q.clear()


class MM:
    def __init__(self):
        self.tts = TTS()
        self.player = Speaker()
        self.rested = 0

    async def rest_small_model(self):
        self.rested += 1

    def spec(self, role):
        return type("Spec", (), {"key": "fake"})()

    def sampling(self, role):
        return {}


class Brain:
    def __init__(self):
        self.models = MM()
        self.settings = type("S", (), {"get": lambda self, k, d=None: d})()
        self.sent: list = []

    async def send(self, m):
        self.sent.append(m)


def test_interrupt_while_speaking_returns_at_once_and_commits_the_turn():
    async def go():
        b = Brain()
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = Engine(), Conv()
        finished: list[Turn] = []

        async def finish(t, *a):
            finished.append(t)

        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)

        async def tick():  # the speaker keeps calling back, so the stall watchdog stays quiet
            while True:
                b.models.player.callbacks += 1
                await asyncio.sleep(0.05)

        ticker = asyncio.create_task(tick())
        t.gen_task = asyncio.create_task(o._generate(t, []))
        for _ in range(100):  # until the whole reply is written and its speech is playing
            await asyncio.sleep(0.01)
            if "t_gen_done" in t.metrics and t.spoken_idx >= 0:
                break
        assert "t_gen_done" in t.metrics and not t.reply_complete
        t0 = time.monotonic()
        await o.interrupt("new_turn", quiet=True)
        waited = time.monotonic() - t0
        await asyncio.sleep(0.05)
        ticker.cancel()
        return t, waited, finished

    t, waited, finished = asyncio.run(go())
    assert t.interrupted
    assert waited < 0.5, f"a new turn waited {waited:.1f}s for the interrupted reply"
    assert finished == [t]  # its history (with "(interrupted)") is committed now, not minutes later


# ------------------------------------------------- before the reply starts (fixes.md entry 20)

class Engine2(Engine):
    """Counts generate() calls; extend / mark / rollback do nothing. With prefill_s, generate first "reads
    the prompt" for that long and stops with GenerationCancelled once cancel() is called (as MLXEngine does);
    with extend_s, extend reads for that long and returns early on cancel (as MLXEngine.extend does)."""

    def __init__(self, prefill_s=0.0, extend_s=0.0):
        super().__init__()
        self.generated = 0
        self.prefill_s = prefill_s
        self.extend_s = extend_s
        self.extending = False

    async def generate(self, conv, frag, params):
        self.generated += 1
        t_end = time.monotonic() + self.prefill_s
        while time.monotonic() < t_end:
            if self.cancelled:
                raise GenerationCancelled()
            await asyncio.sleep(0.01)
        async for piece in super().generate(conv, frag, params):
            yield piece

    async def extend(self, conv, frag):
        n0 = self.cancelled
        t_end = time.monotonic() + self.extend_s
        self.extending = True
        while time.monotonic() < t_end and self.cancelled == n0:
            await asyncio.sleep(0.01)
        self.extending = False

    async def prefill_ahead(self, conv, parts):
        pass

    async def mark(self, conv, keep=False):
        return MarkId((), (), 0)

    async def rollback(self, conv, mark):
        pass


class Brain2(Brain):
    """Adds what _reply reads besides the reply loop: open 3D / diagram lines, agents, readiness."""

    def __init__(self, settings=None):
        super().__init__()
        vals = settings or {}
        self.settings = type("S", (), {"get": lambda self, k, d=None: vals.get(k, d)})()
        self.scenes = type("Sc", (), {"open_scene_line": lambda self: ""})()
        self.diagrams = type("D", (), {"open_line": lambda self: "", "owns": lambda self, sid: False})()
        self.models.ready = asyncio.Event()
        self.models.ready.set()
        self.models.stt = None
        self.spoken: list[str] = []

    async def speak(self, text):
        self.spoken.append(text)


def begin_msg(turn_id="t1", mode="type"):
    m = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
    return m.model_copy(update={"turn_id": turn_id, "mode": mode})


def setup(engine, settings=None):
    b = Brain2(settings)
    o = TurnOrchestrator(b)
    o.conv_engine, o.conv = engine, Conv()
    finished: list[Turn] = []

    async def finish(t, *a):
        finished.append(t)
        t.finished = True
        if o.replying is t:
            o.replying = None

    o._finish = finish
    return b, o, finished


def typed_turn(o, text="what does this button do?", turn_id="t1"):
    t = Turn(id=turn_id, mode="type", begin=begin_msg(turn_id))
    t.text = text
    o.turn = t
    return t


def statuses(b):
    return [m.state for m in b.sent if isinstance(m, P.Status)]


def test_esc_while_thinking_drops_the_turn_before_it_replies():
    """Let go, the screenshot is still being read (spinner), Esc: no reply is generated or spoken."""
    async def go():
        eng = Engine2()
        b, o, finished = setup(eng)
        t = typed_turn(o)
        gate = asyncio.Event()

        async def screenshot_still_loading():
            await gate.wait()

        t.shot_task = asyncio.create_task(screenshot_still_loading())
        t.gen_task = asyncio.create_task(o._run_reply(t))
        await asyncio.sleep(0.05)
        assert o.replying is None and not t.gen_task.done()  # thinking: nothing is "replying" yet
        await o.interrupt("escape")
        gate.set()
        await asyncio.wait_for(t.gen_task, 2)
        return b, eng, t, finished

    b, eng, t, finished = asyncio.run(go())
    assert eng.generated == 0
    assert t.cancelled and t.finished and finished == []
    assert not [m for m in b.sent if isinstance(m, (P.AssistantSentence, P.ErrorMsg))]
    assert statuses(b) == ["thinking", "idle"]


def test_new_chord_while_thinking_drops_the_old_turn():
    """Let go, press again before the old reply starts: only the new turn goes on."""
    async def go():
        eng = Engine2()
        b, o, finished = setup(eng)

        async def prepared(t):
            return None

        o._prepare_for_turn = prepared
        t = typed_turn(o)
        gate = asyncio.Event()

        async def screenshot_still_loading():
            await gate.wait()

        t.shot_task = asyncio.create_task(screenshot_still_loading())
        t.gen_task = asyncio.create_task(o._run_reply(t))
        await asyncio.sleep(0.05)
        await o.on_turn_begin(begin_msg("t2", mode="talk"))
        gate.set()
        await asyncio.wait_for(t.gen_task, 2)
        await asyncio.sleep(0.05)
        return b, o, eng, t

    b, o, eng, t = asyncio.run(go())
    assert eng.generated == 0
    assert t.cancelled
    assert o.turn.id == "t2" and not o.turn.finished
    assert b.models.rested == 1  # the dictation model makes room for the answer
    assert not [m for m in b.sent if isinstance(m, P.AssistantSentence)]
    assert statuses(b)[-1] == "listening"


def test_esc_while_the_prompt_is_read_is_an_interrupt_not_an_error():
    """Esc lands while the final prompt is being read (before the first word): no red buddy, no empty
    error bubble; the turn ends as interrupted."""
    async def go():
        eng = Engine2(prefill_s=2.0)
        b, o, finished = setup(eng)
        t = typed_turn(o)
        t.gen_task = asyncio.create_task(o._run_reply(t))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if o.replying is t:
                break
        await asyncio.sleep(0.05)
        await o.interrupt("escape")
        await asyncio.wait_for(t.gen_task, 2)
        return b, t, finished

    b, t, finished = asyncio.run(go())
    assert not [m for m in b.sent if isinstance(m, P.ErrorMsg)]
    assert "error" not in statuses(b)
    assert statuses(b) == ["thinking", "idle"]
    assert t.interrupted and finished == [t]


def test_a_turn_while_models_load_says_so_and_ends():
    """The turn ends with the "still loading" message; it no longer goes on to fail with a raw error."""
    async def go():
        b, o, _ = setup(Engine2())
        b.models.ready.clear()
        await o.on_turn_begin(begin_msg("t1", mode="talk"))
        await o.on_turn_end(P.TurnEnd(turn_id="t1", reason="released"))
        await asyncio.sleep(0.05)
        return b, o

    b, o = asyncio.run(go())
    errors = [(m.code, m.message) for m in b.sent if isinstance(m, P.ErrorMsg)]
    assert errors == [("models_loading", "Clack is still starting. Try again in a moment.")]
    assert o.turn.finished and o.turn.prep_task is None and o.turn.gen_task is None
    assert "listening" not in statuses(b)


def test_a_dropped_turns_screenshot_stops_being_read():
    """Press, let go without a question, press again: the next turn gets the conversation at once instead of
    waiting for the old screenshot's read (up to ~5 s)."""
    async def go():
        eng = Engine2(extend_s=5.0)
        b, o, _ = setup(eng)
        spec = type("Spec", (), {"key": "fake", "max_image_side": 1024, "image_multiple": 32,
                                 "resolved_coord_format": "norm1000"})()
        b.models.spec = lambda role: spec
        t = Turn(id="t1", mode="talk", begin=begin_msg("t1", mode="talk"))
        o.turn = t
        t.prep_task = asyncio.create_task(asyncio.sleep(0))
        shot = P.TurnScreenshot.model_validate(json.loads((FIXTURES / "turn.screenshot.json").read_text()))
        await o.on_screenshot(shot.model_copy(update={"turn_id": "t1"}))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if eng.extending:
                break
        assert eng.extending  # the screenshot is being read
        await o._abandon(t)
        t0 = time.monotonic()
        async with o._conv_lock:  # what the next turn's _prepare_for_turn needs
            waited = time.monotonic() - t0
        await asyncio.wait_for(t.shot_task, 1)
        return eng, t, waited

    eng, t, waited = asyncio.run(go())
    assert waited < 0.5, f"the next turn waited {waited:.1f}s for the dropped screenshot"
    assert eng.cancelled == 1 and t.l3_mark is None


def test_abandon_cancels_nothing_when_the_turn_reads_nothing():
    async def go():
        eng = Engine2()
        b, o, _ = setup(eng)
        t = typed_turn(o)
        await o._abandon(t)
        return eng

    assert asyncio.run(go()).cancelled == 0


# ------------------------------------------------------------------ the connection breaks, or the Mac sleeps
def real_brain(tmp_path, monkeypatch, load_models=False):
    monkeypatch.setenv("CLACK_HOME", str(tmp_path))
    from clack_brain.server import Brain as RealBrain

    return RealBrain(token="t", load_models=load_models)


async def speaking_turn(b, takes: float = 0.0) -> Turn:
    """A reply in the middle of its speech; stopped, it needs `takes` seconds to wind down."""
    t = Turn(id="old", mode="talk", begin=P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text())))
    t.speech_done = asyncio.Event()

    async def reply():
        await t.speech_done.wait()
        await asyncio.sleep(takes)
        t.finished = True
        b.turns.replying = None

    b.turns.turn = b.turns.replying = t
    t.gen_task = asyncio.create_task(reply())
    await b._status("speaking")
    return t


def test_a_broken_connection_does_not_leave_it_speaking(tmp_path, monkeypatch):
    """bench/soak.py: the app came back, was told "speaking", and that stayed until the next question."""
    async def go():
        b = real_brain(tmp_path, monkeypatch)
        b.models.ready.set()
        await speaking_turn(b)
        await b.shell_gone()
        return b.state

    assert asyncio.run(go()) == "idle"


def test_a_turn_begun_while_the_old_reply_winds_down_is_kept(tmp_path, monkeypatch):
    async def go():
        b = real_brain(tmp_path, monkeypatch)
        b.models.ready.set()
        old = await speaking_turn(b, takes=0.2)
        gone = asyncio.create_task(b.shell_gone())
        await asyncio.sleep(0.05)
        new = b.turns.turn = Turn(id="new", mode="talk", begin=old.begin)  # the app is back and the keys are held
        await b._status("listening")
        await gone
        return b.state, new

    state, new = asyncio.run(go())
    assert not new.cancelled and not new.finished
    assert state == "listening"


def test_sleep_while_the_models_load_does_not_say_ready(tmp_path, monkeypatch):
    async def go():
        b = real_brain(tmp_path, monkeypatch, load_models=True)
        await b.handle(P.SystemEvent(kind="sleep"))
        before = b.state
        b.models.ready.set()
        await b._status("error", "Something went wrong")  # one reply failed: that is over after a sleep
        await b.handle(P.SystemEvent(kind="sleep"))
        return before, b.state

    assert asyncio.run(go()) == ("loading", "idle")


def test_a_second_connection_ends_what_the_first_was_waiting_for(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from clack_brain.server import create_app

    b = real_brain(tmp_path, monkeypatch)
    gone = []

    async def shell_gone():
        gone.append(b.ws is not None)

    b.shell_gone = shell_gone
    hello = (FIXTURES / "hello.json").read_text()
    with TestClient(create_app(b)) as c:
        head = {"Authorization": "Bearer t"}
        with c.websocket_connect("/ws", headers=head) as one:
            one.send_text(hello)
            one.receive_text()
            with c.websocket_connect("/ws", headers=head) as two:
                two.send_text(hello)
                two.receive_text()
                assert gone == [True]
    assert gone == [True, False]


def test_a_line_whose_sound_never_ends_is_no_error(monkeypatch):
    async def go():
        b = Brain()
        o = TurnOrchestrator(b)
        t = Turn(id="t1", mode="talk", begin=P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text())))
        real = asyncio.wait_for
        monkeypatch.setattr("clack_brain.turn.asyncio.wait_for", lambda what, s: real(what, 0.05 if s == 30 else s))

        async def reply(turn):
            await o._say_line(turn, "I didn't catch that.")

        o._reply = reply
        await o._run_reply(t)
        t.speech.cancel()
        return b, t, o

    b, t, o = asyncio.run(go())
    assert not [m for m in b.sent if isinstance(m, P.ErrorMsg)]
    assert t.finished and o.replying is None
