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
_ARROW = re.compile(r"\s*(<-->|<->|-->|->|=>|→|⟶|⇒|--)\s*")
_KIND = {"<-->": "both", "<->": "both", "--": "line"}
_NOTE = re.compile(r"^(.*?)\s*\((.*)\)\s*$")


@dataclass
class Node:
    """A box: its id (from the name), the name shown, and an optional one-line note."""

    id: str
    label: str
    note: str = ""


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

    def node(self, node_id: str) -> Node | None:
        """The box with this id. Calls: nothing. Needs: nothing."""
        return next((n for n in self.nodes if n.id == node_id), None)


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
        names, arrows = pieces[0::2], pieces[1::2]
        label = ""
        if ":" in names[-1]:
            names[-1], label = names[-1].split(":", 1)
        nodes = [box(n) for n in names]
        for k, arrow in enumerate(arrows):
            a, b = nodes[k], nodes[k + 1]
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
