"""Parse the one-line diagram the talk model writes: [DIAGRAM:title; A -> B: label; B -> C]. Pure.

The model only names boxes and arrows, never coordinates (layout.py places them), so a diagram
costs a few dozen tokens inside the reply instead of a separate generation. The parser is
forgiving: "->", "-->", "=>" and "→" are arrows, "--" is a plain line, "<->" points both ways,
"|" works as well as ";", a chain "A -> B -> C" makes two arrows, and a box can carry a short
note in parentheses: "Compressor (squeezes the gas)". The model also writes steps as a list
("A -> B; C: finds the file; D"): a box on its own takes "name: note", and joins on from the step
before it if nothing else connects it. A repeated arrow keeps both labels ("SYN / ACK").

Calls: re only.
Needs: nothing from other Clack files (the syntax is taught in prompt/system_prompt.md).
Used by: diagram/manager.py (build), bench/diagram_speed.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_NODES = 10
MAX_EDGES = 14
MAX_NAME = 28  # characters in a box name
MAX_NOTE = 44  # characters in a box's note
MAX_EDGE_LABEL = 26

# longest first, so "-->" is not read as "--" then ">"
_ARROW = re.compile(r"\s*(<-->|<->|-->|->|=>|→|⟶|⇒|<--|<-|←|--)\s*")
_BACKWARD = {"<--", "<-", "←"}  # "A <- B": B leads to A
_KIND = {"<-->": "both", "<->": "both", "--": "line"}
_NOTE = re.compile(r"^(.*?)\s*\((.*)\)\s*$")


@dataclass
class Node:
    """A box: its id (from the name), the name shown, an optional one-line note, and for a process
    map its lane and shape (process | decision | terminal | data)."""

    id: str
    label: str
    note: str = ""
    lane: str = ""
    kind: str = "process"


@dataclass
class Edge:
    """An arrow (or plain line, or two-way arrow) between two boxes, with an optional label."""

    src: str
    dst: str
    label: str = ""
    kind: str = "arrow"  # arrow | line | both


@dataclass
class Spec:
    """A parsed diagram: title, boxes in first-seen order, and connections."""

    title: str = ""
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    lanes: list[str] = field(default_factory=list)  # process maps only, top to bottom

    def node(self, node_id: str) -> Node | None:
        """The box with this id. Calls: nothing. Needs: nothing."""
        return next((n for n in self.nodes if n.id == node_id), None)


def _expand_lists(names: list[str], arrows: list[str]) -> tuple[list[str], list[str]]:
    """In an arrow chain, "Run tests, Build artifact" between two arrows means two steps in a row:
    split it, joining the parts with arrows (the last name's ": label" stays where it is).
    Calls: nothing. Needs: a statement split into names and the arrows between them."""
    out_n, out_a = [], []
    for k, name in enumerate(names):
        head = name.split(":", 1)[0] if k == len(names) - 1 else name
        parts = [p for p in head.split(",") if p.strip()] if "," in head else [name]
        if len(parts) > 1 and k == len(names) - 1 and ":" in name:
            parts[-1] += ":" + name.split(":", 1)[1]
        for j, part in enumerate(parts):
            if j:
                out_a.append("->")
            out_n.append(part)
        if k < len(arrows):
            out_a.append(arrows[k])
    return out_n, out_a


def node_id(name: str) -> str:
    """A stable id for a box name: lower case, words joined by underscores. Calls: re. Needs: nothing."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "box"


def _clip(s: str, n: int) -> str:
    """Trim to n characters at a word boundary. Calls: nothing. Needs: nothing."""
    s = " ".join(s.split()).strip(" .,:;\"'")
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    return cut or s[:n]


def parse(text: str) -> Spec | None:
    """The diagram in a [DIAGRAM:...] tag's text, or None if it has fewer than two boxes.

    Calls: box (inner), _clip, node_id. Needs: the tag's text without the brackets or "DIAGRAM:".
    """
    spec = Spec()
    ids: dict[str, Node] = {}

    def box(raw: str) -> Node | None:
        """The node for a box written as "Name" or "Name (note)", creating it on first use."""
        raw = raw.strip().strip("\"'")
        m = _NOTE.match(raw)
        name, note = (m.group(1), m.group(2)) if m and m.group(1).strip() else (raw, "")
        name = _clip(name, MAX_NAME)
        if not name:
            return None
        nid = node_id(name)
        n = ids.get(nid)
        if n is None:
            if len(ids) >= MAX_NODES:
                return None
            n = ids[nid] = Node(nid, name, _clip(note, MAX_NOTE))
            spec.nodes.append(n)
        elif note and not n.note:
            n.note = _clip(note, MAX_NOTE)
        return n

    parts = [p for p in re.split(r"[;|\n]", text) if p.strip()]
    prev: Node | None = None  # the last box of the statement before
    lone: list[tuple[Node | None, Node]] = []  # boxes written on their own, with the box before them
    for i, part in enumerate(parts):
        pieces = _ARROW.split(part)
        if len(pieces) == 1:  # no arrow: the title (first part) or a box on its own ("Name: note" too)
            if i == 0 and not spec.title:
                spec.title = _clip(part, 60)
                continue
            name, sep, note = part.partition(":")
            n = box(f"{name} ({note})" if sep and note.strip() and "(" not in part else name)
            if n is not None:
                lone.append((prev, n))
                prev = n
            continue
        # pieces: name, arrow, name, arrow, name ...; a label after the last name's ":"
        names, arrows = _expand_lists(pieces[0::2], pieces[1::2])
        label = ""
        if ":" in names[-1]:
            names[-1], label = names[-1].split(":", 1)
        nodes = [box(n) for n in names]
        for k, arrow in enumerate(arrows):
            a, b = nodes[k], nodes[k + 1]
            if arrow in _BACKWARD:
                a, b = b, a
            if a is None or b is None or a.id == b.id:
                continue
            lab = _clip(label, MAX_EDGE_LABEL) if k == len(arrows) - 1 else ""
            dup = next((e for e in spec.edges if e.src == a.id and e.dst == b.id), None)
            if dup is not None:  # the same arrow again (a message sent twice): one arrow, both labels
                if lab and lab not in dup.label:
                    dup.label = _clip(f"{dup.label} / {lab}" if dup.label else lab, MAX_EDGE_LABEL * 2)
                continue
            if len(spec.edges) < MAX_EDGES:
                spec.edges.append(Edge(a.id, b.id, lab, _KIND.get(arrow, "arrow")))
        prev = nodes[-1] or prev
    # steps written as a list ("A -> B; C: does this; D") follow on from the step before them
    linked = {e.src for e in spec.edges} | {e.dst for e in spec.edges}
    for before, n in lone:
        if n.id not in linked and before is not None and before.id != n.id and len(spec.edges) < MAX_EDGES:
            spec.edges.append(Edge(before.id, n.id))
            linked |= {before.id, n.id}
    return spec if len(spec.nodes) >= 2 else None


# ------------------------------------------------------------------ process maps
MAP_MAX_NODES = 16
MAP_MAX_EDGES = 24
MAP_MAX_LANES = 5
# a step whose name ends with one of these is a data store (drawn as a cylinder)
DATA_WORDS = frozenset("""
database databases db cache storage disk table tables queue bucket warehouse ledger index repository repo
records inbox log logs
""".split())


_LANE_LIST = re.compile(r"^[^:>]{1,30}:\s*[^,]+,\s*[^,]+")  # "You: Pick item, Pay": a lane and its steps


def wants_map(text: str) -> bool:
    """Should this [DIAGRAM] be drawn as a process map? Yes if it has lanes, a decision step or more
    than 8 steps: the model writes maps inside [DIAGRAM] tags as often as inside [MAP] ones.
    Calls: _ARROW, _LANE_LIST. Needs: the tag text."""
    parts = [p.strip() for p in re.split(r"[;|\n]", text) if p.strip()]
    if any(len(_ARROW.split(p)) == 1 and _LANE_LIST.match(p) for p in parts[1:] or parts):
        return True
    names = [n.split(":")[0].strip() for p in parts for n in _ARROW.split(p)[0::2]]
    if any(n.endswith("?") for n in names):
        return True
    return len({node_id(n) for n in names if n}) > 8


_FILLER = frozenset("the a an your my our their its to of".split())


def _gist(nid: str) -> str:
    """A step id without filler words, to match "send_the_request" with "send_request". Calls: nothing."""
    return " ".join(w for w in nid.split("_") if w not in _FILLER)


def parse_map(text: str) -> Spec | None:
    """The process map in a [MAP:...] tag's text, or None if it has fewer than three steps.

    Same arrows as [DIAGRAM], plus lanes: "You: Pick item, Pay" puts those steps in the lane "You"
    (lanes run top to bottom in the order written). A step's shape is worked out, so the model spends
    no words on it: a name ending in "?" is a decision, one ending in a data word ("Order database")
    is a data store, a step nothing leads into or nothing leaves is a start or end, anything else is
    a process step. A step named slightly differently later ("Send the request" for "Send request")
    is the same step. A step in no lane joins the lane of the step before it.
    Calls: box (inner), _clip, node_id, rapidfuzz.fuzz.ratio. Needs: the tag text without "MAP:".
    """
    from rapidfuzz import fuzz

    spec = Spec()
    ids: dict[str, Node] = {}
    asked: set[str] = set()  # steps written with a "?" somewhere

    def box(raw: str, lane: str = "") -> Node | None:
        """The step for "Name" or "Name (note)", creating it (or finding it under a near-identical name)."""
        raw = raw.strip().strip("\"'")
        m = _NOTE.match(raw)
        name, note = (m.group(1), m.group(2)) if m and m.group(1).strip() else (raw, "")
        name = _clip(name, MAX_NAME)
        if not name:
            return None
        nid = node_id(name)
        n = ids.get(nid)
        if n is None:  # the same step under slightly different words? ("Send the request", "Recieve")
            key = _gist(nid)
            n = next((ids[k] for k in ids if _gist(k) == key), None)
            if n is None:
                score, best = max(((fuzz.ratio(key, _gist(k)), k) for k in ids), default=(0, ""))
                if score >= 93:  # a typo, not a different step ("Ship order" / "Shop order" is 90)
                    n = ids[best]
        if n is None:
            if len(ids) >= MAP_MAX_NODES:
                return None
            n = ids[nid] = Node(nid, name, _clip(note, MAX_NOTE), lane)
            spec.nodes.append(n)
        if name.endswith("?"):
            asked.add(n.id)
            if not n.label.endswith("?"):
                n.label = name
        if note and not n.note:
            n.note = _clip(note, MAX_NOTE)
        if lane and not n.lane:
            n.lane = lane
        return n

    parts = [p for p in re.split(r"[;|\n]", text) if p.strip()]
    prev: Node | None = None  # the last step of the statement before
    lone: list[tuple[Node | None, Node]] = []  # steps written on their own, with the step before them
    lane_steps: dict[str, list[Node]] = {}  # each lane's steps in the order they were listed
    # with lanes anywhere ("You: Pick item, Pay" or "lanes: ..."), every "X: step" is a lane of one step;
    # with none, "X: what it does" is a step and its note, as in a simple [DIAGRAM]
    has_lanes = any(len(_ARROW.split(p)) == 1 and (_LANE_LIST.match(p.strip()) or p.strip().lower().startswith("lanes:"))
                    for p in parts)
    for i, part in enumerate(parts):
        pieces = _ARROW.split(part)
        if len(pieces) == 1:
            head, sep, rest = part.partition(":")
            if sep and head.strip().lower() == "title":
                spec.title = _clip(rest, 60)
            elif sep and rest.strip() and not has_lanes and "," not in rest and head.strip().lower() not in ("lanes", "lane"):
                # "Name: what it does" with no list: a step and its note (as in [DIAGRAM])
                n = box(f"{head} ({rest})")
                if n is not None:
                    lone.append((prev, n))
                    prev = n
            elif sep and rest.strip():  # "Lane: step, step"
                lane = _clip(head, 24)
                if head.strip().lower() in ("lanes", "lane"):  # "lanes: A, B, C" just names them
                    for name in rest.split(","):
                        if _clip(name, 24) and _clip(name, 24) not in spec.lanes and len(spec.lanes) < MAP_MAX_LANES:
                            spec.lanes.append(_clip(name, 24))
                    continue
                if lane not in spec.lanes:
                    if len(spec.lanes) >= MAP_MAX_LANES:
                        lane = spec.lanes[-1]
                    else:
                        spec.lanes.append(lane)
                for step in rest.split(","):
                    n = box(step, lane)
                    if n is not None and n not in lane_steps.setdefault(lane, []):
                        lane_steps[lane].append(n)
            elif i == 0 and not spec.title:
                spec.title = _clip(part, 60)
            else:
                n = box(part)
                if n is not None:
                    lone.append((prev, n))
                    prev = n
            continue
        names, arrows = _expand_lists(pieces[0::2], pieces[1::2])
        label = ""
        if ":" in names[-1]:
            names[-1], label = names[-1].split(":", 1)
        nodes = [box(n) for n in names]
        for k, arrow in enumerate(arrows):
            a, b = nodes[k], nodes[k + 1]
            if arrow in _BACKWARD:
                a, b = b, a
            if a is None or b is None or a.id == b.id:
                continue
            lab = _clip(label, MAX_EDGE_LABEL) if k == len(arrows) - 1 else ""
            dup = next((e for e in spec.edges if e.src == a.id and e.dst == b.id), None)
            if dup is not None:
                if lab and lab not in dup.label:
                    dup.label = _clip(f"{dup.label} / {lab}" if dup.label else lab, MAX_EDGE_LABEL * 2)
                continue
            if len(spec.edges) < MAP_MAX_EDGES:
                spec.edges.append(Edge(a.id, b.id, lab, _KIND.get(arrow, "arrow")))
        prev = nodes[-1] or prev
    if len(spec.nodes) < 3:
        return None
    # Steps nothing connects follow on from where they were written: a lone step after the statement
    # before it, a listed step after the step before it in its lane (the first one leads to the next).
    # With no arrows at all, every listed step follows the one written before it.
    linked = lambda: {e.src for e in spec.edges} | {e.dst for e in spec.edges}  # noqa: E731
    if not spec.edges:
        for a, b in zip(spec.nodes, spec.nodes[1:]):
            spec.edges.append(Edge(a.id, b.id))
    for before, n in lone:
        if n.id not in linked() and before is not None and before.id != n.id and len(spec.edges) < MAP_MAX_EDGES:
            spec.edges.append(Edge(before.id, n.id))
    for steps in lane_steps.values():
        for k, n in enumerate(steps):
            if n.id in linked() or len(spec.edges) >= MAP_MAX_EDGES:
                continue
            if k > 0:
                spec.edges.append(Edge(steps[k - 1].id, n.id))
            elif len(steps) > 1:
                spec.edges.append(Edge(n.id, steps[1].id))
    # a step in no lane joins the lane of the step that leads into it (else the first lane)
    if spec.lanes:
        for _ in range(len(spec.nodes)):
            for n in spec.nodes:
                if not n.lane:
                    src = next((e.src for e in spec.edges if e.dst == n.id and ids[e.src].lane), None)
                    dst = next((e.dst for e in spec.edges if e.src == n.id and ids[e.dst].lane), None)
                    if src or dst:
                        n.lane = ids[src or dst].lane
        for n in spec.nodes:
            n.lane = n.lane or spec.lanes[0]
        spec.lanes = [ln for ln in spec.lanes if any(n.lane == ln for n in spec.nodes)]
    # shapes
    into = {e.dst for e in spec.edges}
    out_of = {e.src for e in spec.edges}
    for n in spec.nodes:
        last = n.label.lower().rstrip("?").split()[-1] if n.label.split() else ""
        if n.id in asked:
            n.kind = "decision"
        elif last in DATA_WORDS:
            n.kind = "data"
        elif (n.id not in into or n.id not in out_of) and (n.id in into or n.id in out_of):
            n.kind = "terminal"
    return spec
