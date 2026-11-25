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


# ------------------------------------------------------------------ process maps
import re as _re  # noqa: E402

from clack_brain.diagram.map_layout import layout_map  # noqa: E402
from clack_brain.diagram.spec import parse_map  # noqa: E402

ORDER = ("Ordering online; You: Pick item, Pay, Get parcel; Shop: Check stock?, Charge card, Ship order; Bank: Approve payment?; "
         "Pick item -> Check stock? -> Pay: in stock; Check stock? -> Pick item: sold out; Pay -> Approve payment? -> Charge card: yes; "
         "Approve payment? -> Pay: declined; Charge card -> Ship order -> Order database; Ship order -> Get parcel")
MAPS = {
    "order": ORDER,
    "web": ("Loading a web page; You: Type address, See page; Browser: In cache?, Ask DNS, Send request, Draw page; DNS: Find IP; "
            "Server: Build page, Page database; Type address -> In cache?; In cache? -> Draw page: yes; In cache? -> Ask DNS: no; "
            "Ask DNS -> Find IP -> Send request -> Build page; Build page -> Page database -> Build page; Build page -> Draw page -> See page"),
    "ci": ("Shipping code; Developer: Push code, Fix code; CI server: Run tests, Tests pass?, Build image; Cloud: Deploy, Healthy?, "
           "Roll back; Push code -> Run tests -> Tests pass?; Tests pass? -> Fix code: no; Fix code -> Push code; Tests pass? -> Build image: yes; "
           "Build image -> Deploy -> Healthy?; Healthy? -> Roll back: no; Healthy? -> Done: yes"),
    "er": ("Emergency room triage; Patient: Arrive, Go home; Nurse: Check vitals, Critical?, Waiting room; Doctor: Treat now, Examine, Admit?; "
           "Arrive -> Check vitals -> Critical?; Critical? -> Treat now: yes; Critical? -> Waiting room: no; Waiting room -> Examine -> Admit?; "
           "Treat now -> Admit?; Admit? -> Ward: yes; Admit? -> Go home: no"),
    "flow": ("How a compiler works; Source code -> Lexer -> Parser -> Type check?; Type check? -> Optimizer: ok; "
             "Type check? -> Error report: errors; Optimizer -> Code generator -> Machine code; Parser -> Symbol table; Type check? -> Symbol table"),
}


def legs(path: str):
    """The straight runs of a connector path (M, L and the ends of its rounded Q corners)."""
    toks = _re.findall(r"([MLQ])([-\d.]+),([-\d.]+)(?: ([-\d.]+),([-\d.]+))?", path)
    out, cur = [], None
    for cmd, *nums in toks:
        x, y = float(nums[0]), float(nums[1])
        if cmd == "M":
            cur = (x, y)
        elif cmd == "L":
            out.append((cur, (x, y)))
            cur = (x, y)
        else:  # Q: control point at the corner, then the end
            cur = (float(nums[2]), float(nums[3]))
    return out


def test_parse_map_lanes_shapes_and_near_duplicate_names():
    s = parse_map(ORDER)
    assert s.title == "Ordering online" and s.lanes == ["You", "Shop", "Bank"]
    kinds = {n.id: n.kind for n in s.nodes}
    assert kinds["check_stock"] == "decision" and kinds["approve_payment"] == "decision"
    assert kinds["order_database"] == "data" and kinds["get_parcel"] == "terminal" and kinds["charge_card"] == "process"
    assert s.node("order_database").lane == "Shop"  # in no lane: joins the step that leads into it
    s = parse_map("title: Web; lanes: Browser, Server; Browser: Send request; Server: Reply; "
                  "Send the request -> Reply -> Show the page; Show page -> Done")
    assert [n.label for n in s.nodes] == ["Send request", "Reply", "Show the page", "Done"]  # "Send the request" is the same step
    assert s.title == "Web" and s.node("show_the_page").lane == "Server"


def test_parse_map_rejects_tiny_and_caps_big():
    assert parse_map("Tiny; A -> B") is None
    big = parse_map("Big; " + "; ".join(f"L{i % 7}: S{i}" for i in range(30)) + "; " + " -> ".join(f"S{i}" for i in range(30)))
    assert len(big.nodes) <= 16 and len(big.lanes) <= 5


def test_maps_keep_steps_apart_in_their_lanes_and_connectors_off_the_steps():
    for name, text in MAPS.items():
        spec = parse_map(text)
        L = layout_map(spec)
        boxes = {b.id: b for b in L.boxes}
        for a, b in itertools.combinations(L.boxes, 2):
            assert not overlaps(a, b, 6), (name, a.label, b.label)
        lane = {ln.label: ln for ln in L.lanes}
        for n in spec.nodes:
            if lane:
                band, b = lane[n.lane], boxes[n.id]
                assert band.y <= b.y and b.y + b.h <= band.y + band.h, (name, n.label)
        for r in L.routes:
            for (ax, ay), (bx, by) in legs(r.path):
                assert abs(ax - bx) < 0.6 or abs(ay - by) < 0.6, (name, r.src, r.dst, r.path)  # right angles only
                steps = max(1, int(max(abs(bx - ax), abs(by - ay)) / 3))
                for k in range(steps + 1):
                    x, y = ax + (bx - ax) * k / steps, ay + (by - ay) * k / steps
                    for v, b in boxes.items():
                        if v in (r.src, r.dst):
                            continue
                        assert not (b.x + 2 < x < b.x + b.w - 2 and b.y + 2 < y < b.y + b.h - 2), (name, r.src, r.dst, "through", v)


def test_a_decision_never_sends_two_branches_out_of_one_corner():
    for name, text in MAPS.items():
        L = layout_map(parse_map(text))
        for b in (b for b in L.boxes if b.kind == "decision"):
            starts = [tuple(round(v) for v in legs(r.path)[0][0]) for r in L.routes if r.src == b.id]
            assert len(starts) == len(set(starts)), (name, b.label, starts)


def test_hand_offs_to_the_next_lane_drop_straight_down():
    L = layout_map(parse_map(ORDER))
    r = next(r for r in L.routes if (r.src, r.dst) == ("pick_item", "check_stock"))
    (a, b), = legs(r.path)
    assert a[0] == b[0] and b[1] > a[1]


def test_map_message_and_reply_loop():
    dm = DiagramManager()
    d = dm.build(ORDER, detailed=True)
    msg = dm.show_msg(d, "t1", 1)
    P.brain_adapter.validate_python(json.loads(msg.model_dump_json()))
    assert msg.shape == "lanes" and [ln.label for ln in msg.lanes] == ["You", "Shop", "Bank"] and msg.header > 0
    assert {b.kind for b in msg.boxes} == {"process", "decision", "terminal", "data"}
    assert dm.focus_msg("approve payment", "t1", 2).node_id == "approve_payment"
    tags = [e for e in parse_all("One sentence. [MAP:" + ORDER + "] Here's a map.") if isinstance(e, Tag)]
    assert [t.name for t in tags] == ["MAP"]


def test_a_diagram_with_lanes_or_decisions_is_drawn_as_a_map():
    from clack_brain.diagram.spec import wants_map

    # what the 9B really wrote (bench/results/diagrams, --set maps): map syntax in a [DIAGRAM] tag
    order = ("Online order; You: Add item to cart, Checkout, Pay for order; Shop: Process payment, Prepare item, "
             "Ship order; Carrier: Deliver package; Checkout -> Process payment -> Prepare item -> Ship order -> Deliver package")
    assert wants_map(order) and not wants_map(HEAT) and not wants_map(LAW)
    assert wants_map("Git merge; Branch A -> Merge point; Branch B -> Merge point; Merge conflict?; Conflict resolved? -> Final commit")
    d = DiagramManager().build(order)
    assert d.layout.shape == "lanes" and len(d.spec.lanes) == 3
    linked = {e.src for e in d.spec.edges} | {e.dst for e in d.spec.edges}
    assert all(n.id in linked for n in d.spec.nodes)  # "Add item to cart" and "Pay for order" join their lane
    bank = DiagramManager().build("Loan approval; You: Apply, Provide info; Bank: Check score?, Verify assets?; Credit bureau: Get report?")
    assert len(bank.spec.edges) == 4  # no arrows at all: the steps follow the order written


def test_focus_finds_a_box_by_its_note():
    dm = DiagramManager()
    dm.build("ER; Triage -> Stabilize; Triage: Assess severity; Stabilize: Treat life threats; Stabilize -> Diagnosis")
    assert dm.focus_msg("Assess severity", "t", 0).node_id == "triage"
    assert dm.focus_msg("Treat life threats", "t", 1).node_id == "stabilize"


def test_commas_in_an_arrow_chain_and_backward_arrows():
    s = parse_map("Deploy; Laptop: Write code, Push to repo; CI server: Run tests, Build artifact; Production: Deploy app; "
                  "Write code -> Push to repo -> Run tests, Build artifact -> Deploy app")
    assert [n.label for n in s.nodes] == ["Write code", "Push to repo", "Run tests", "Build artifact", "Deploy app"]
    assert ("run_tests", "build_artifact") in {(e.src, e.dst) for e in s.edges}
    s = parse("Merge; Merged <- Branch A; Merged <- Branch B: combine")
    assert {(e.src, e.dst, e.label) for e in s.edges} == {("branch_a", "merged", ""), ("branch_b", "merged", "combine")}
