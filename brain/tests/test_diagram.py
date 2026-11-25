"""2D diagrams: parsing the one-line [DIAGRAM] tag, laying it out, and the manager ([FOCUS], clicks)."""

import asyncio
import itertools
import json
from pathlib import Path

from clack_brain import protocol as P
from clack_brain.diagram.layout import layout
from clack_brain.diagram.manager import DiagramManager
from clack_brain.diagram.spec import MAX_NODES, parse
from clack_brain.parse.tags import Tag, TagParser, parse_all, parse_tag

HEAT = ("How a heat pump heats your home; Evaporator (absorbs outside heat) -> Compressor: cold gas; "
        "Compressor -> Condenser (releases heat inside): hot gas; Condenser -> Expansion valve: warm liquid; "
        "Expansion valve -> Evaporator: cold liquid")
WEB = ("Loading a web page; Browser -> DNS: name; DNS -> Browser: IP address; Browser -> Server: request; "
       "Server -> Database: query; Database -> Server: rows; Server -> Browser: HTML")
LAW = "How a bill becomes law; Bill drafted -> House vote -> Senate vote -> Conference -> President signs -> Law"
PHOTO = ("Photosynthesis; Sunlight -> Chloroplast; Water -> Chloroplast; Carbon dioxide -> Chloroplast; "
         "Chloroplast (makes sugar) -> Glucose; Chloroplast -> Oxygen: released")


# ------------------------------------------------------------------ parsing
def test_parse_title_boxes_notes_and_labels():
    s = parse(HEAT)
    assert s.title == "How a heat pump heats your home"
    assert [n.label for n in s.nodes] == ["Evaporator", "Compressor", "Condenser", "Expansion valve"]
    assert s.node("evaporator").note == "absorbs outside heat"
    assert [(e.src, e.dst, e.label) for e in s.edges][0] == ("evaporator", "compressor", "cold gas")
    assert len(s.edges) == 4


def test_parse_chain_separators_and_arrow_kinds():
    s = parse(LAW)
    assert len(s.nodes) == 6 and len(s.edges) == 5
    s = parse("Kinds | A --> B | B -- C | C <-> D | D => E | E → F")
    assert [e.kind for e in s.edges] == ["arrow", "line", "both", "arrow", "arrow"]


def test_parse_what_the_model_really_wrote():
    # from bench/diagram_speed.py runs on the 9B: no title, lone boxes, slashes in names
    s = parse("Browser Address Bar -> Domain Name System (DNS) -> Web Server; DNS looks up IP address; "
              "Browser connects to server and downloads page")
    assert s.title == "" and s.node("domain_name_system").note == "DNS"
    assert len(s.nodes) == 5 and all(len(n.label) <= 28 for n in s.nodes)
    s = parse(" Drafted -> House/Votes: introduced in committee; House/Votes -> Senate/Votes: both chambers agree")
    assert [n.label for n in s.nodes] == ["Drafted", "House/Votes", "Senate/Votes"]


def test_parse_rejects_what_is_not_a_diagram_and_caps_size():
    assert parse("Just a title") is None
    assert parse("Title; A -> A") is None
    big = parse("Big; " + "; ".join(f"N{i} -> N{i + 1}" for i in range(30)))
    assert len(big.nodes) == MAX_NODES
    assert len({(e.src, e.dst) for e in big.edges}) == len(big.edges)  # no repeated arrows


# ------------------------------------------------------------------ layout
def overlaps(a, b, pad=0.0):
    return not (a.x + a.w + pad <= b.x or b.x + b.w + pad <= a.x or a.y + a.h + pad <= b.y or b.y + b.h + pad <= a.y)


def test_each_kind_of_diagram_gets_its_shape():
    assert layout(parse(HEAT)).shape == "ring"
    assert layout(parse(LAW)).shape == "snake"
    assert layout(parse(PHOTO)).shape in ("rows", "columns")
    assert layout(parse(WEB)).shape in ("rows", "columns")


def test_layouts_never_overlap_boxes_and_route_every_arrow():
    for text in (HEAT, WEB, LAW, PHOTO, "Hub; A -> B; A -> C; A -> D; A -> E; B -> F; C -> F; D -> F; E -> F"):
        L = layout(parse(text))
        assert len(L.routes) == len(parse(text).edges)
        for a, b in itertools.combinations(L.boxes, 2):
            assert not overlaps(a, b, 8), (text, a.label, b.label)
        for b in L.boxes:
            assert b.x >= 0 and b.y >= 0 and b.x + b.w <= L.width and b.y + b.h <= L.height
        for r in L.routes:
            assert r.path.startswith("M") and (" L" in r.path or " Q" in r.path)


def test_arrow_labels_do_not_cover_each_other():
    L = layout(parse(WEB))
    rects = [(r.lx - (len(r.label) * 6.6 + 12) / 2, r.ly - 9, r.lx + (len(r.label) * 6.6 + 12) / 2, r.ly + 9)
             for r in L.routes if r.label]
    for a, b in itertools.combinations(rects, 2):
        assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])


def test_ring_goes_clockwise_from_the_top():
    L = layout(parse("Water cycle; Evaporation -> Condensation -> Rain -> Collection -> Evaporation"))
    first, second = L.boxes[0], L.boxes[1]
    assert first.cy == min(b.cy for b in L.boxes)  # starts at the top
    assert second.cx > first.cx  # and goes right


# ------------------------------------------------------------------ manager
def test_manager_builds_focuses_and_answers_clicks():
    dm = DiagramManager()
    d = dm.build(HEAT)
    assert dm.owns(d.id) and dm.open_id == d.id
    msg = dm.show_msg(d, "t1", 1)
    assert isinstance(msg, P.DiagramShow) and len(msg.boxes) == 4 and msg.idx == 1
    P.brain_adapter.validate_python(json.loads(msg.model_dump_json()))  # a valid wire message
    assert dm.focus_msg("the compressor", "t1", 2).node_id == "compressor"
    assert dm.focus_msg("Expansion valve", "t1", 3).node_id == "expansion_valve"
    assert dm.focus_msg("photosynthesis", "t1", 3) is None  # not a box of this diagram
    assert dm.box_name(d.id, "condenser") == "Condenser"
    assert "Boxes: Evaporator, Compressor, Condenser, Expansion valve" in dm.open_line()
    dm.closed(d.id)
    assert dm.open_line() == "" and dm.focus_msg("Compressor", "t1", 4) is None


def test_focus_needs_a_diagram():
    assert DiagramManager().focus_msg("Compressor", "t", 0) is None


# ------------------------------------------------------------------ tags
def test_diagram_tag_with_a_semicolon_is_still_a_tag_not_speech():
    evs = parse_all("Here's a quick diagram. [DIAGRAM; Drafted -> House vote -> Law] Then it becomes law.")
    tags = [e for e in evs if isinstance(e, Tag)]
    assert len(tags) == 1 and tags[0].name == "DIAGRAM"
    assert parse(tags[0].args) is not None
    assert "Drafted" not in "".join(e.text for e in evs if not isinstance(e, Tag))


def test_long_diagram_tag_streams_in_pieces():
    text = "[DIAGRAM:" + HEAT + "] Next sentence."
    p = TagParser()
    evs = []
    for i in range(0, len(text), 4):
        evs += p.feed(text[i:i + 4])
    evs += p.finish()
    assert [e.name for e in evs if isinstance(e, Tag)] == ["DIAGRAM"]


def test_focus_tag_carries_its_box_name_as_label():
    t = parse_tag(Tag("FOCUS", "Compressor", "[FOCUS:Compressor]"))
    assert t.label == "Compressor" and t.text == "Compressor"


def test_box_click_asks_about_the_box():
    from clack_brain.turn import Turn, TurnOrchestrator

    class B:
        diagrams = DiagramManager()
        settings = type("S", (), {"get": lambda self, k, d=None: d})()

    b = B()
    d = b.diagrams.build(HEAT)
    o = TurnOrchestrator(b)
    begin = P.TurnBegin.model_validate(json.loads((Path(__file__).parents[2] / "protocol/fixtures/turn.begin.json").read_text()))
    t = Turn(id="t", mode="part_click", begin=begin)
    t.scene_click = (d.id, "compressor")
    text = asyncio.run(o._transcript(t))
    assert "Compressor" in text and "How a heat pump heats your home" in text


def test_steps_written_as_a_list_join_up_and_repeated_arrows_keep_both_labels():
    s = parse("Web loading; User types URL -> Browser request: sends data; Server receives request: finds file; "
              "Browser renders: shows page")
    assert [n.label for n in s.nodes] == ["User types URL", "Browser request", "Server receives request", "Browser renders"]
    assert s.node("server_receives_request").note == "finds file"
    assert [(e.src, e.dst) for e in s.edges] == [("user_types_url", "browser_request"),
                                                 ("browser_request", "server_receives_request"),
                                                 ("server_receives_request", "browser_renders")]
    s = parse("TCP handshake; Client -> Server: SYN; Server -> Client: SYN-ACK; Client -> Server: ACK")
    assert [(e.src, e.dst, e.label) for e in s.edges] == [("client", "server", "SYN / ACK"), ("server", "client", "SYN-ACK")]


def test_labels_on_two_close_arrows_move_aside_instead_of_overlapping():
    L = layout(parse("TCP handshake; Client -> Server: SYN; Server -> Client: SYN-ACK"))
    (a, b) = [r for r in L.routes]
    wa, wb = len(a.label) * 6.6 + 12, len(b.label) * 6.6 + 12
    assert abs(a.lx - b.lx) >= (wa + wb) / 2 or abs(a.ly - b.ly) >= 18


def test_reply_with_a_diagram_sends_it_and_the_focus_steps_in_order():
    """The real reply loop (TurnOrchestrator._generate) with a fake model streaming a diagram reply."""
    from clack_brain.turn import Turn, TurnOrchestrator

    reply = ("Water keeps moving between the sea, the sky and the land. "
             "[DIAGRAM:Water cycle; Evaporation -> Condensation: rises; Condensation -> Rain; Rain -> Evaporation] "
             "Here's a quick diagram. [FOCUS:Evaporation] The sun heats water until it rises. "
             "[FOCUS:Condensation] High up it cools into clouds. Then it falls as [FOCUS:Rain].")

    class Engine:
        async def generate(self, conv, frag, params):
            for i in range(0, len(reply), 5):
                yield reply[i:i + 5]

    class Conv:
        last_stats = None

    class MM:
        tts = player = None
        def spec(self, role): return type("Spec", (), {"key": "fake"})()
        def sampling(self, role): return {}

    class B:
        diagrams = DiagramManager()
        models = MM()
        settings = type("S", (), {"get": lambda self, k, d=None: {"voice.tts_enabled": False}.get(k, d)})()
        sent: list = []
        async def send(self, m): self.sent.append(m)

    async def go():
        b = B()
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = Engine(), Conv()
        async def finish(*a): pass
        o._finish = finish
        begin = P.TurnBegin.model_validate(json.loads((Path(__file__).parents[2] / "protocol/fixtures/turn.begin.json").read_text()))
        t = Turn(id="t1", mode="talk", begin=begin)
        await asyncio.wait_for(o._generate(t, []), 5)
        return b.sent, t

    sent, t = asyncio.run(go())
    shows = [m for m in sent if isinstance(m, P.DiagramShow)]
    focus = [m for m in sent if isinstance(m, P.DiagramFocus)]
    said = " ".join(m.text for m in sent if isinstance(m, P.AssistantSentence))
    assert len(shows) == 1 and shows[0].title == "Water cycle" and t.diagram_id == shows[0].diagram_id
    assert [f.node_id for f in focus] == ["evaporation", "condensation", "rain"]
    assert [f.idx for f in focus] == sorted(f.idx for f in focus) and shows[0].idx <= focus[0].idx
    assert "DIAGRAM" not in said and "Evaporation ->" not in said  # the tag is never spoken
    assert said.endswith("Then it falls as Rain.")  # a [FOCUS] standing in for the word still says it
