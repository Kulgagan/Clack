"""Where the buddy points: grounding, snapping to on-screen words, and the zoom race (pointing.Pointing.overlays).

The model calls (grounding, zoom) are stubbed; everything else is the real TurnOrchestrator.
"""

import asyncio
import json
from pathlib import Path

from clack_brain import protocol as P
from clack_brain.parse.tags import Tag, parse_tag
from clack_brain.turn import Turn, TurnOrchestrator
from clack_brain.vision import coords as C

FIXTURES = Path(__file__).parents[2] / "protocol" / "fixtures"
# 1440 x 932 pt display (the turn.begin fixture), 2x capture, 1024 x 672 model image, 0..1000 grid
GEOM = C.TurnGeometry(C.Size(1024, 672), C.Size(2880, 1864), C.Size(1440, 932), "norm1000")


class FakeSettings:
    def __init__(self, **over):
        self.values = {"pointing.snap": True, "pointing.ground": True, "pointing.zoom": True, **over}

    def get(self, key, default=None):
        return self.values.get(key, default)


class FakeBrain:
    def __init__(self, **settings):
        self.settings = FakeSettings(**settings)
        self.sent: list[P.Msg] = []

    async def send(self, msg):
        self.sent.append(msg)


def setup(grounded=(500, 500), zoom=None, zoom_wait: asyncio.Event | None = None, **settings):
    """An orchestrator and an open turn; grounding answers `grounded` (model numbers), zoom `zoom`."""
    b = FakeBrain(**settings)
    o = TurnOrchestrator(b)
    begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
    t = Turn(id=begin.turn_id, mode="talk", begin=begin)
    t.geom = GEOM
    t.full_image = object()
    t.screen_text = "[screen] App: Preview | Window: Heat pump.pdf"
    o.turn = t
    calls = {"zoom": 0}

    async def ground(_t, _label, _kind):
        return list(grounded) if grounded else None

    async def zoom_refine(_t, _x, _y, _label):
        calls["zoom"] += 1
        if zoom_wait is not None:
            await zoom_wait.wait()
        return zoom

    o.pointing.ground = ground
    o.pointing.zoom_refine = zoom_refine
    return o, t, b, calls


def point(label="Compressor", x=480, y=470):
    return parse_tag(Tag("POINT", f"{x},{y}:{label}", f"[POINT:{x},{y}:{label}]"))


def run(coro):
    return asyncio.run(coro)


def test_point_snaps_to_words_on_screen_and_keeps_the_screen_line():
    async def go():
        o, t, b, calls = setup(grounded=(500, 500))  # -> (720, 466) pt
        await o.on_screen_text(P.TurnScreenText(turn_id=t.id, items=[
            P.ScreenTextItem(text="Compressor", frame=[690, 440, 100, 22]),
            P.ScreenTextItem(text="Outside air", frame=[90, 600, 90, 16])]))
        t.tags_log.append({})
        out = await o.pointing.overlays(t, point(), idx=1)
        return t, out, calls

    t, out, calls = run(go())
    assert len(out) == 1 and isinstance(out[0], P.OverlayPoint)
    assert (out[0].x, out[0].y, out[0].snapped) == (740, 451, True)
    assert calls["zoom"] == 0  # landed on its words: no close-up needed
    assert t.screen_text.startswith("[screen]")  # the screen line for the prompt is a different thing


def test_zoom_aims_a_point_with_nothing_to_snap_to():
    async def go():
        o, t, b, calls = setup(grounded=(500, 500), zoom=(733.0, 480.0))
        t.tags_log.append({})
        return await o.pointing.overlays(t, point("the low-pressure gas arrow"), idx=1), calls

    out, calls = run(go())
    assert calls["zoom"] == 1
    assert (out[0].x, out[0].y, out[0].snapped) == (733.0, 480.0, False)


def test_sentence_starting_first_shows_grounded_point_then_the_zoomed_one():
    async def go():
        gate = asyncio.Event()
        o, t, b, calls = setup(grounded=(500, 500), zoom=(760.0, 500.0), zoom_wait=gate)
        t.tags_log.append({})
        task = asyncio.create_task(o.pointing.overlays(t, point("the warm liquid arrow"), idx=2))
        await asyncio.sleep(0.01)
        t.sentence_started(2)  # its sentence begins while the zoom is still working
        out = await asyncio.wait_for(task, 1)
        gate.set()  # the zoom lands
        await asyncio.sleep(0.05)
        return out, b.sent

    out, sent = run(go())
    assert (out[0].x, out[0].y) == (720, 466)  # grounded, on time
    late = [m for m in sent if isinstance(m, P.OverlayPoint)]
    assert len(late) == 1 and (late[0].idx, late[0].x, late[0].y) == (2, 760.0, 500.0)


def test_late_zoom_is_dropped_once_the_speech_has_moved_on():
    async def go():
        gate = asyncio.Event()
        o, t, b, calls = setup(grounded=(500, 500), zoom=(760.0, 500.0), zoom_wait=gate)
        t.tags_log.append({})
        task = asyncio.create_task(o.pointing.overlays(t, point("the warm liquid arrow"), idx=2))
        await asyncio.sleep(0.01)
        t.sentence_started(2)
        await asyncio.wait_for(task, 1)
        t.sentence_started(3)  # next part already
        gate.set()
        await asyncio.sleep(0.05)
        return b.sent

    assert not [m for m in run(go()) if isinstance(m, P.OverlayPoint)]


def test_late_zoom_stops_working_when_the_next_sentence_starts():
    """A zoom whose point could no longer be shown is cancelled, so it stops using the model."""
    async def go():
        gate = asyncio.Event()
        stopped = asyncio.Event()
        o, t, b, calls = setup(grounded=(500, 500), zoom=(760.0, 500.0), zoom_wait=gate)

        async def zoom_refine(_t, _x, _y, _label):
            try:
                await gate.wait()
            except asyncio.CancelledError:
                stopped.set()
                raise
            return (760.0, 500.0)

        o.pointing.zoom_refine = zoom_refine
        t.tags_log.append({})
        task = asyncio.create_task(o.pointing.overlays(t, point("the warm liquid arrow"), idx=2))
        await asyncio.sleep(0.01)
        t.sentence_started(2)
        await asyncio.wait_for(task, 1)
        t.sentence_started(3)
        await asyncio.wait_for(stopped.wait(), 1)
        return b.sent

    assert not [m for m in run(go()) if isinstance(m, P.OverlayPoint)]


def test_interrupt_stops_grounding_still_in_progress():
    async def go():
        o, t, b, calls = setup(grounded=None)
        stopped = asyncio.Event()

        async def ground(_t, _label, _kind):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                stopped.set()
                raise

        o.pointing.ground = ground

        class MM:
            player = type("P", (), {"clear": lambda self: None})()

        o.b.models = MM()
        o.replying = t
        t.tags_log.append({})
        task = asyncio.create_task(o.pointing.overlays(t, point(), idx=0))
        t.model_work.append(task)
        await asyncio.sleep(0.01)
        await o.interrupt("escape", quiet=True)
        await asyncio.wait_for(stopped.wait(), 1)
        return task

    assert run(go()).cancelled()


def test_no_zoom_for_a_sentence_already_spoken_or_when_turned_off():
    async def go(spoken, **settings):
        o, t, b, calls = setup(grounded=(500, 500), zoom=(760.0, 500.0), **settings)
        t.tags_log.append({})
        t.sentence_started(spoken)
        await o.pointing.overlays(t, point("the warm liquid arrow"), idx=2)
        return calls["zoom"]

    assert run(go(3)) == 0
    assert run(go(-1, **{"pointing.zoom": False})) == 0
    assert run(go(-1)) == 1


def test_grounding_is_trusted_far_from_the_replys_guess():
    async def go():
        o, t, b, calls = setup(grounded=(900, 100), **{"pointing.zoom": False})
        t.tags_log.append({})
        return await o.pointing.overlays(t, point("crossover point", x=100, y=900), idx=0)

    out = run(go())
    assert (out[0].x, out[0].y) == (1296, 93.2)  # the grounded spot, not the reply's own guess
