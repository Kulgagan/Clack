"""Precise grounding on a fork of the conversation (Phase 2 finding).

The 9B writes coarse, rounded coordinates when it answers conversationally
(sentence first, tag after), but lands within a few units of 1000 when asked
to reply only with a tag. So each visual tag's label is re-asked as a focused
question on a fork taken right after the screenshot. The fork reuses the warm
image prefix, so it costs about 25 prefill and 12 decode tokens.

Calls: engine.fork and engine.generate (MLXEngine reuses its cache; OpenAICompatEngine
    resends the conversation), parse.tags.parse_all / parse_tag (reads the tag out of the reply).
Needs: an engine with a `fork` method (otherwise returns None), the
    conversation handle and the mark right after the screenshot (from turn.py).
Used by: pointing.py (background grounding task for POINT / CIRCLE tags).
"""

from __future__ import annotations

from ..llm.engine import Fragment, GenParams, MarkId, TextPart
from ..parse.tags import Tag, parse_all, parse_tag

GREEDY = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=40)


def question(label: str, kind: str) -> str:
    """Build the focused re-ask: a POINT question, or a CIRCLE box question for kind="box".

    Calls: nothing. Needs: nothing from other files.
    """
    if kind == "box":
        return (f"\nDraw a box around '{label}'. Reply only with [CIRCLE:x1,y1,x2,y2:{label}], "
                "where x1,y1 is the top-left corner and x2,y2 the bottom-right corner.")
    return f"\nPoint at '{label}'. Reply only with [POINT:x,y:{label}]."


async def ground(engine, conv, mark: MarkId, label: str, kind: str = "point") -> list[float] | None:
    """Model-space numbers (2 for a point, 4 for a box) or None.

    Calls: engine.fork(conv, mark), engine.generate (greedy, stops at "]"),
        parse.tags.parse_all / parse_tag.
    Needs: an engine with `fork`, the conversation and image mark from turn.py.
        The caller converts the numbers with vision/coords.py and snaps them with
        vision/snap.py.
    """
    fork_fn = getattr(engine, "fork", None)
    if fork_fn is None or not label.strip():
        return None
    fork = await fork_fn(conv, mark)
    if fork is None:
        return None
    out = []
    async for piece in engine.generate(fork, Fragment(open_parts=[TextPart(question(label, kind))]), GREEDY):
        out.append(piece)
        if "]" in piece:
            break
    want = "CIRCLE" if kind == "box" else "POINT"
    n = 4 if kind == "box" else 2
    for ev in parse_all("".join(out)):
        if isinstance(ev, Tag) and ev.name == want:
            p = parse_tag(ev)
            if p and len(p.numbers) == n:
                return p.numbers
    return None
