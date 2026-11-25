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


# ------------------------------------------------------------------ auto-points
from clack_brain.pointing import label_key, named_element  # noqa: E402
from clack_brain.vision.snap import Element  # noqa: E402


def word(i, text, x, y, w=120, h=22):
    return Element(id=1_000_000 + i, role="AXStaticText", frame=(x, y, w, h), title=text)


def test_label_key_keeps_names_and_drops_sentences_stubs_and_common_words():
    assert label_key("Positional Encoding") == "positional encoding"
    assert label_key("Multi-Head Attention") == "multi head attention"
    assert label_key("Compressor") == "compressor"
    assert label_key("784") == "784"
    assert label_key("But what is a neural network? | Deep learning chapter 1 - YouTube") is None  # a title
    for stub in ("File", "Edit", "92", "", "Search", "Layer", "of the"):
        assert label_key(stub) is None, stub


def test_named_element_takes_the_first_name_said_whole_words_and_one_of_a_kind():
    ws = [word(0, "Compressor", 690, 440), word(1, "Condenser", 1060, 440), word(2, "Attention", 600, 300),
          word(3, "Multi-Head Attention", 600, 330), word(4, "Add & Norm", 600, 400), word(5, "Add & Norm", 600, 500)]
    el, key = named_element("The compressor squeezes the gas and sends it to the condenser.", ws)
    assert key == "compressor" and el.id == ws[0].id
    assert named_element("Then the condensers warm the room.", ws) is None  # whole words only
    assert named_element("Multi-head attention lets every word look at the others.", ws)[1] == "multi head attention"
    assert named_element("It goes through add norm.", ws) is None  # two of them: ambiguous
    assert named_element("It goes through add norm.", ws, inside=(500, 450, 800, 560))[0].id == ws[5].id
    assert named_element("The compressor squeezes the gas.", ws, skip={"compressor"}) is None
    coil = [word(0, "Condenser (indoor coil)", 1060, 440)]
    assert named_element("The condenser warms the room.", coil)[0].id == coil[0].id
    assert named_element("The condenser, the indoor coil, warms the room.", coil) is not None


def reply_loop(reply: str, words: list[P.ScreenTextItem], stroke: bool = False):
    """The real reply loop (TurnOrchestrator._generate) with a fake model streaming `reply`; the model's
    own tags come back as a point at their numbers, with no grounding."""
    class Engine:
        async def generate(self, conv, frag, params):
            for i in range(0, len(reply), 4):
                yield reply[i:i + 4]

    class MM:
        tts = player = None
        def spec(self, role): return type("Spec", (), {"key": "fake"})()
        def sampling(self, role): return {}

    class B:
        models = MM()
        settings = FakeSettings(**{"voice.tts_enabled": False})
        sent: list = []
        async def send(self, m): self.sent.append(m)

    async def go():
        b = B()
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = Engine(), type("Conv", (), {"last_stats": None})()
        async def finish(*a): pass
        o._finish = finish
        async def overlays(t, p, idx, log_i=-1):
            return [P.OverlayPoint(turn_id=t.id, idx=idx, display_id=t.display_id, x=p.numbers[0], y=p.numbers[1],
                                   label=p.label, snapped=False)]
        o.pointing.overlays = overlays
        begin = P.TurnBegin.model_validate(json.loads((FIXTURES / "turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)
        t.geom = GEOM
        o.turn = t
        await o.on_screen_text(P.TurnScreenText(turn_id=t.id, items=words))
        if stroke:
            t.strokes.append(P.TurnStroke.model_validate({"turn_id": t.id, "kind": "circle", "bbox": [100, 100, 1400, 900],
                                                          "points": [[100, 100], [1400, 900]]}))
        await asyncio.wait_for(o._generate(t, []), 5)
        return b.sent, t

    return asyncio.run(go())


HEAT_PUMP_WORDS = [P.ScreenTextItem(text="Compressor", frame=[690, 440, 100, 22]),
                   P.ScreenTextItem(text="Condenser (indoor coil)", frame=[1080, 460, 200, 22]),
                   P.ScreenTextItem(text="Expansion valve", frame=[640, 720, 150, 22])]


def test_a_sentence_that_names_on_screen_text_without_a_tag_points_at_it():
    reply = ("This diagram shows how a heat pump moves heat. [POINT:740,450:Compressor] The compressor squeezes "
             "the gas so it gets hot. Then the hot gas reaches the condenser, which warms your room. After that "
             "the expansion valve drops the pressure. [SEEN:a heat pump diagram]")
    sent, t = reply_loop(reply, HEAT_PUMP_WORDS)
    sentences = {m.idx: m.text for m in sent if isinstance(m, P.AssistantSentence)}
    points = sorted((m for m in sent if isinstance(m, P.OverlayPoint)), key=lambda m: m.idx)
    assert [p.label for p in points] == ["Compressor", "Condenser (indoor coil)", "Expansion valve"]
    assert "condenser" in sentences[points[1].idx] and "expansion valve" in sentences[points[2].idx]
    assert (points[1].x, points[1].y) == (1180, 471) and points[1].snapped  # the middle of the words
    assert len({p.idx for p in points}) == 3  # one stop per sentence
    assert t.metrics["points_auto"] == 2
    assert [x["args"] for x in t.tags_log if x["name"] == "AUTO_POINT"] == ["Condenser (indoor coil)", "Expansion valve"]


def test_a_tag_written_after_its_sentence_is_not_doubled_by_an_auto_point():
    reply = ("You circled the heat pump. The compressor squeezes the gas. [POINT:740,450:Compressor] "
             "It gets very hot.")
    sent, t = reply_loop(reply, HEAT_PUMP_WORDS, stroke=True)
    points = [m for m in sent if isinstance(m, P.OverlayPoint)]
    assert [p.label for p in points] == ["Compressor"] and "points_auto" not in t.metrics


def test_no_auto_points_when_the_reply_is_not_about_the_screen_or_draws_a_diagram():
    sent, t = reply_loop("A compressor is a pump for gas. Fridges and heat pumps both use one.", HEAT_PUMP_WORDS)
    assert not [m for m in sent if isinstance(m, P.OverlayPoint)]
    sent, t = reply_loop("On your screen is a heat pump. The compressor squeezes the gas.", HEAT_PUMP_WORDS)
    assert [m.label for m in sent if isinstance(m, P.OverlayPoint)] == ["Compressor"]  # the same, about the screen


def test_a_grounding_answer_in_the_corner_keeps_the_replys_own_guess():
    async def go(grounded, guess):
        o, t, b, calls = setup(grounded=grounded, **{"pointing.zoom": False, "pointing.snap": False})
        t.tags_log.append({})
        out = await o.pointing.overlays(t, point("the return statement", x=guess[0], y=guess[1]), idx=0)
        return (out[0].x, out[0].y), t.metrics

    (xy, m) = run(go((11, 10), (480, 470)))
    assert (round(xy[0]), round(xy[1])) == (691, 438) and m["points_ground_corner"] == 1  # the reply's guess, not (16, 9)
    (xy, m) = run(go((11, 10), (12, 12)))
    assert (round(xy[0]), round(xy[1])) == (16, 9) and "points_ground_corner" not in m  # the Apple menu really is up there
