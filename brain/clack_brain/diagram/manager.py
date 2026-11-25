"""Diagrams drawn this session and which one is open (the fast 2D stand-in for 3D models).

A [DIAGRAM:...] tag (a simple flowchart) or a [MAP:...] tag (a detailed process map with lanes,
decisions and loops) in the talk reply is parsed and laid out at once (no model call), and shown
when its sentence starts. [FOCUS:box] highlights a box of the open diagram and moves the buddy to
it. While a diagram is open, L3 lists its boxes so follow-up questions can focus them, and a click
on a box asks about it.

Calls: diagram.spec.parse / parse_map, diagram.layout.layout, diagram.map_layout.layout_map,
    protocol (DiagramShow, DiagramFocus),
    rapidfuzz (box names in [FOCUS]).
Needs: nothing else.
Used by: server.Brain (brain.diagrams), turn.py ([DIAGRAM] / [FOCUS] tags, box clicks, L3 line).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz

from .. import protocol as P
from .layout import Layout, layout
from .map_layout import layout_map
from .spec import Spec, node_id, parse, parse_map, wants_map

PREFIX = "dg_"  # diagram ids; 3D scenes use "sc_" (both arrive as ui.part_clicked / ui.scene_closed)
FOCUS_MATCH = 72  # WRatio a [FOCUS] name needs to pick a box


@dataclass
class Diagram:
    """A built diagram: its id, the parsed spec and the placed layout."""

    id: str
    spec: Spec
    layout: Layout


class DiagramManager:
    """Diagrams built this session, and the one open in the shell.

    Calls: parse, layout. Needs: nothing.
    """

    def __init__(self) -> None:
        """No diagrams yet. Calls: nothing. Needs: nothing."""
        self.diagrams: dict[str, Diagram] = {}
        self.open_id: str | None = None

    @staticmethod
    def owns(some_id: str) -> bool:
        """Is this a diagram id (not a 3D scene)? Calls: nothing. Needs: nothing."""
        return some_id.startswith(PREFIX)

    def build(self, text: str, detailed: bool = False) -> Diagram | None:
        """Parse and lay out a [DIAGRAM] tag's text (or with detailed, a [MAP] process map's); it becomes
        the open diagram. None if it is too small to draw. Calls: parse / parse_map, layout / layout_map.
        Needs: the tag text."""
        detailed = detailed or wants_map(text)  # lanes or decisions written in a [DIAGRAM] make it a map
        spec = parse_map(text) if detailed else parse(text)
        if spec is None:
            return None
        d = Diagram(PREFIX + uuid.uuid4().hex[:8], spec, layout_map(spec) if detailed else layout(spec))
        self.diagrams[d.id] = d
        self.open_id = d.id
        return d

    def show_msg(self, d: Diagram, turn_id: str, idx: int) -> P.DiagramShow:
        """The diagram.show message for a built diagram. Calls: protocol. Needs: nothing."""
        L = d.layout
        return P.DiagramShow(
            turn_id=turn_id, idx=idx, diagram_id=d.id, title=d.spec.title, width=L.width, height=L.height, shape=L.shape,
            boxes=[P.DiagramBox(id=b.id, label=b.label, note=b.note, x=b.x, y=b.y, w=b.w, h=b.h,  # type: ignore[arg-type]
                                name_lines=b.name_lines, note_lines=b.note_lines, kind=b.kind) for b in L.boxes],
            routes=[P.DiagramRoute(src=r.src, dst=r.dst, label=r.label, kind=r.kind, path=r.path, lx=r.lx, ly=r.ly)  # type: ignore[arg-type]
                    for r in L.routes],
            lanes=[P.DiagramLane(label=ln.label, y=ln.y, h=ln.h) for ln in L.lanes], header=L.header)

    def find_box(self, name: str) -> str | None:
        """The id of the open diagram's box that `name` means (exact id, else the best fuzzy match).
        Calls: node_id, rapidfuzz.fuzz.WRatio. Needs: an open diagram."""
        d = self.diagrams.get(self.open_id or "")
        name = name.strip()
        if d is None or not name:
            return None
        nid = node_id(name)
        if d.spec.node(nid):
            return nid
        score, best = max(((fuzz.WRatio(name.lower(), n.label.lower()), n.id) for n in d.spec.nodes), default=(0, None))
        if score >= FOCUS_MATCH:
            return best
        # the model sometimes names a box by its note: "[FOCUS:Assess severity]" for "Triage (assess severity)"
        score, best = max(((fuzz.WRatio(name.lower(), n.note.lower()), n.id) for n in d.spec.nodes if n.note), default=(0, None))
        return best if score >= FOCUS_MATCH + 8 else None

    def focus_msg(self, name: str, turn_id: str, idx: int) -> P.DiagramFocus | None:
        """diagram.focus for a [FOCUS:box] tag, if the open diagram has that box. Calls: find_box."""
        box = self.find_box(name)
        if box is None or self.open_id is None:
            return None
        return P.DiagramFocus(turn_id=turn_id, idx=idx, diagram_id=self.open_id, node_id=box)

    def box_name(self, diagram_id: str, box_id: str) -> str | None:
        """A box's name, for a click on it in the panel. Calls: nothing. Needs: the ids from ui.part_clicked."""
        d = self.diagrams.get(diagram_id)
        n = d.spec.node(box_id) if d else None
        return n.label if n else None

    def title(self, diagram_id: str) -> str:
        """A diagram's title ("the diagram" if it has none). Calls: nothing. Needs: nothing."""
        d = self.diagrams.get(diagram_id)
        return (d.spec.title if d else "") or "the diagram"

    def open_line(self) -> str:
        """The "[diagram open] title. Boxes: ..." line for L3, or "" if none is open. Calls: nothing."""
        d = self.diagrams.get(self.open_id or "")
        if d is None:
            return ""
        boxes = ", ".join(n.label for n in d.spec.nodes)
        return f"\n[diagram open] {d.spec.title or 'Untitled'}. Boxes: {boxes}. Use [FOCUS:box name] to point at one."

    def closed(self, diagram_id: str) -> None:
        """Forget the open diagram when the shell reports ui.scene_closed. Calls: nothing."""
        if self.open_id == diagram_id:
            self.open_id = None
