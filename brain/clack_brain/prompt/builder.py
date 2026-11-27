"""Prompt layers L1 / L2 / L3 (BUILD.md 7.2, 8.1).

L1 = system prompt (rules, coordinate format, memory, daily summaries), built
once per conversation. L2 = text-only history. L3 = this turn: screenshot,
screen line, optional element list / stroke crop / 3D line, and the transcript.
The layers are ordered so the engine can cache each prefix.

Calls: llm.engine.ChatMessage, vision.coords (coord_spec,
    format_model_number).
Needs: the .md templates in this folder (system_prompt.md, cleanup_prompt.md,
    scene_prompt.md), memory text from memory/store.py, and the model's coord format.
Used by: turn.py (most functions), dictation/cleanup.py and scene3d/generate.py
    (load_prompt), scene3d/manager.py (scene_line).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..llm.engine import ChatMessage
from ..vision.coords import coord_spec, format_model_number

PROMPT_DIR = Path(__file__).parent

AGENT_RULE = (
    "\nAgents:\n- If they ask you to do a multi-step task on their computer (create, organize, research, "
    "schedule), reply in one sentence and add [AGENT:clear task description].\n"
)
AX_RULE = (
    "- Image 1 may come with a list of on-screen elements like #12 button \"Export\" @ 1180,44. "
    "To point at one of them, you can write [POINT:#12] instead of coordinates.\n"
)

# Explaining things that are not on screen: a quick 2D flowchart, or for a bigger process a [MAP]
# process map with lanes and decisions (both inline, no extra model call), or the old 3D model (a separate generation of about 2 minutes on
# the 9B) when visuals.models_3d is on.
DIAGRAM_RULE = (
    "Explaining things that are not on screen:\n"
    "- When they ask how something works, or about a process, cycle, flow or structure that is not on\n"
    "  screen, answer with a quick diagram: one sentence that answers, then \"Here's a quick diagram.\",\n"
    "  then the [DIAGRAM] tag, then walk through it with a [FOCUS] right before the words about each box.\n"
    "  If image 1 already shows it, point at it on screen instead.\n"
    "- [DIAGRAM:title; A -> B: label; B -> C]  draws a simple flowchart in a panel. 3 to 8 boxes named\n"
    "  in 1 to 3 words; arrow labels are optional. A box may have a short note in parentheses:\n"
    "  Compressor (squeezes the gas). Write the whole tag on one line.\n"
    "- Only for how something works or happens. A fact, a number, a name, a definition or a quick answer\n"
    "  gets no diagram and no \"Here's a quick diagram.\"\n"
    "- [FOCUS:box name]  highlights that box of your diagram and moves the cursor to it.\n"
    "- Never use [POINT] for something that is not in image 1.\n"
    "- For example, for \"how does the water cycle work?\":\n"
    "  Water keeps moving between the sea, the sky and the land. Here's a quick diagram.\n"
    "  [DIAGRAM:Water cycle; Evaporation -> Condensation: rises; Condensation -> Rain: clouds; Rain -> Collection; Collection -> Evaporation: sun heats]\n"
    "  [FOCUS:Evaporation] The sun heats water until it rises as vapor.\n"
    "  [FOCUS:Condensation] High up, the vapor cools into clouds. [FOCUS:Rain] When the drops get\n"
    "  heavy they fall as rain. [FOCUS:Collection] It gathers in rivers and seas, and starts again.\n"
    "- For a bigger process with several people or parts, a yes or no decision, or a loop (6 to 14 steps),\n"
    "  make the same tag a process map: \"Lane: step, step\" puts steps in a lane (2 to 4 lanes, for who or\n"
    "  what does them), a step ending in \"?\" is a decision, and every step still needs its arrows, with\n"
    "  the decision's arrows labelled. For example, for \"how does ordering online work?\":\n"
    "  You pick something, and the shop and your bank do the rest. Here's a map of the whole process.\n"
    "  [DIAGRAM:Ordering online; You: Pick item, Pay, Get parcel; Shop: In stock?, Ship order; Bank: Approve payment?; Pick item -> In stock? -> Pay: yes; In stock? -> Pick item: no; Pay -> Approve payment? -> Ship order: yes; Approve payment? -> Pay: declined; Ship order -> Get parcel]\n"
    "  [FOCUS:In stock?] First the shop checks it has your item.\n"
    "  [FOCUS:Approve payment?] When you pay, your bank approves the charge or sends you back.\n"
    "  [FOCUS:Ship order] Then the shop ships it, [FOCUS:Get parcel] and the parcel comes to you.\n"
)
SCENE3D_RULE = (
    "3D models:\n"
    "- [SCENE3D:object and the parts to label]  when the answer is about a real physical object or\n"
    "  structure (an engine, a molecule, an organ, a building) and a 3D model would help. Also say\n"
    "  something like \"I'll pull up a 3D model\".\n"
    "- [FOCUS3D:part_id]  highlights a part of the open 3D model.\n"
)

# {@x,y} in system_prompt.md: an example point, written per mille of image 1 and shown in the model's format.
EXAMPLE_XY = re.compile(r"\{@(\d+),(\d+)\}")


def example_xy(text: str, fmt: str, wi: int | None, hi: int | None) -> str:
    """Write the prompt's example points ({@500,130}, per mille) in the model's coordinate format.

    Calls: vision.coords.format_model_number. Needs: the coord format (and image size for image_px).
    """
    def one(m: re.Match) -> str:
        x, y = int(m.group(1)) / 1000, int(m.group(2)) / 1000
        if fmt == "norm1":
            sx, sy = x, y
        elif fmt == "image_px" and wi and hi:
            sx, sy = x * wi, y * hi
        else:
            sx, sy = x * 1000, y * 1000
        return f"{format_model_number(sx, fmt)},{format_model_number(sy, fmt)}"

    return EXAMPLE_XY.sub(one, text)


# Rough token budget for L2 in a 16K context (BUILD.md 7.2).
L2_BUDGET = 6000
CHARS_PER_TOKEN = 4


def load_prompt(name: str) -> str:
    """Read a prompt template from this folder.

    Calls: nothing. Needs: the named .md file next to this module.
    """
    return (PROMPT_DIR / name).read_text()


def clip_chars(text: str, max_tokens: int) -> str:
    """Keep whole lines from the top until about max_tokens (4 chars per token).

    Calls: nothing. Needs: nothing from other files.
    """
    limit = max_tokens * CHARS_PER_TOKEN
    if len(text) <= limit:
        return text
    lines = text.splitlines()
    out: list[str] = []
    total = 0
    for line in lines:  # keep the top (headings and oldest-first lists are trimmed by callers)
        if total + len(line) + 1 > limit:
            break
        out.append(line)
        total += len(line) + 1
    return "\n".join(out)


def build_l1(
    *,
    coord_format: str,
    image_size: tuple[int, int] | None,
    profile_md: str,
    volatile_md: str,
    daily: list[str],
    agents_enabled: bool = False,
    ax_in_prompt: bool = False,
    models_3d: bool = False,
) -> ChatMessage:
    """Fill system_prompt.md: example points, coordinate spec, optional AX / agent rules, diagram (or 3D) rule,
    memory, daily summaries.

    Calls: load_prompt("system_prompt.md"), example_xy, vision.coords.coord_spec, clip_chars.
    Needs: PROFILE.md / VOLATILE.md / daily summaries (memory/store.py), the
        coord format (llm/profiles.py) and the agents.enabled / pointing.ax_in_prompt / visuals.models_3d settings.
    """
    tpl = load_prompt("system_prompt.md")
    wi, hi = image_size or (None, None)
    spec = coord_spec(coord_format, wi, hi)
    text = (
        example_xy(tpl, coord_format, wi, hi).replace("{COORD_SPEC}", spec)
        .replace("{AX_RULE}", AX_RULE if ax_in_prompt else "")
        .replace("{AGENT_RULE}", AGENT_RULE if agents_enabled else "")
        .replace("{VISUAL_RULE}", SCENE3D_RULE if models_3d else DIAGRAM_RULE)
        .replace("{PROFILE}", clip_chars(profile_md.strip() or "(nothing yet)", 300))
        .replace("{VOLATILE}", clip_chars(volatile_md.strip() or "(nothing yet)", 300))
        .replace("{DAILY}", "\n".join(d.strip() for d in daily if d.strip()) or "(none)")
    )
    return ChatMessage("system", text)


MEMORY_HEADING = "About the user:"  # system_prompt.md: everything from here on is the user's memory


def stable_prefix(l1_text: str) -> str | None:
    """The part of a built L1 before the user's memory (PROFILE, VOLATILE, daily summaries). It only
    changes with the model, the prompt files and a few settings, so MLXEngine keeps its prefilled cache
    for the next conversation and launch. None if the prompt has no memory section.
    Calls: nothing. Needs: L1 text from build_l1.
    """
    i = l1_text.find(MEMORY_HEADING)
    return l1_text[:i] if i > 0 else None


@dataclass
class HistoryTurn:
    """One past turn kept in L2 as text: what the user said, the reply, what was seen.

    Calls: nothing. Needs: turn results from turn.py.
    """

    user: str
    assistant: str  # tags stripped
    seen: str = ""
    interrupted: bool = False
    extra: dict = field(default_factory=dict)

    def messages(self) -> list[ChatMessage]:
        """The user/assistant message pair, marking interruptions and appending [SEEN:...].

        Calls: llm.engine.ChatMessage. Needs: nothing else.
        """
        a = self.assistant.strip()
        if self.interrupted:
            a = (a + " (interrupted)").strip()
        if self.seen:
            a = f"{a} [SEEN:{self.seen}]".strip()
        return [ChatMessage("user", self.user.strip() or "(no words)"), ChatMessage("assistant", a or "(no reply)")]

    def approx_tokens(self) -> int:
        """Rough token count (4 chars per token). Calls: nothing. Needs: nothing."""
        return (len(self.user) + len(self.assistant) + len(self.seen) + 40) // CHARS_PER_TOKEN


def trim_history(turns: list[HistoryTurn], max_turns: int = 20, budget: int = L2_BUDGET,
                 headroom: float = 0.0) -> list[HistoryTurn]:
    """Drop the oldest turns until L2 fits the turn count and token budget.

    With headroom (0 to 1), turns that have to go are dropped down to (1 - headroom) of both limits: dropping
    any turn means re-reading all of L2, so with 0.25 and 20 turns that happens every 5 turns instead of on
    every turn once the conversation is full (turn.py _commit_history).

    Calls: HistoryTurn.approx_tokens. Needs: max_turns from conversation.history_turns.
    """
    if headroom > 0 and (len(turns) > max_turns or sum(t.approx_tokens() for t in turns) > budget):
        max_turns = max(1, int(max_turns * (1 - headroom)))
        budget = int(budget * (1 - headroom))
    out = list(turns[-max_turns:])
    while out and sum(t.approx_tokens() for t in out) > budget:
        out.pop(0)
    return out


def screen_line(app: str, window: str, wi: int, hi: int, now: datetime | None = None) -> str:
    """The "[screen] App | Window | Image 1 is WxH | HH:MM" line (placed after the image).

    Calls: nothing. Needs: app and window names from the shell's turn.begin.
    """
    now = now or datetime.now()
    parts = [f"App: {app or 'unknown'}"]
    if window:
        parts.append(f"Window: {window}")
    parts.append(f"Image 1 is {wi}x{hi}")
    parts.append(now.strftime("%H:%M"))
    return "[screen] " + " | ".join(parts) + "\n"


def stroke_text(kind: str, model_box: tuple[float, float, float, float] | None, model_pt: tuple[float, float] | None,
                fmt: str, with_crop: bool = True) -> str:
    """Describe the user's point or circle in model coordinates, introducing image 2 (the crop) when
    there is one (with_crop; a big circle has none).

    Calls: vision.coords.format_model_number. Needs: the stroke converted by turn.py.
    """
    f = lambda v: format_model_number(v, fmt)  # noqa: E731
    show = " When you talk about it or its parts, point at them in image 1."
    if kind == "point" and model_pt:
        return f"\n[user pointed] at {f(model_pt[0])},{f(model_pt[1])} in image 1. Image 2 is a zoomed view around it.{show}\n"
    if model_box:
        x1, y1, x2, y2 = model_box
        zoom = " Image 2 is a zoomed view of it." if with_crop else ""
        return f"\n[user circled] region {f(x1)},{f(y1)},{f(x2)},{f(y2)} in image 1.{zoom}{show}\n"
    return ""


def scene_line(title: str, parts: list[tuple[str, str]]) -> str:
    """The "[3D model open] title. Parts: id (name), ..." line (up to 60 parts).

    Calls: nothing. Needs: the open scene from scene3d/manager.py.
    """
    listed = ", ".join(f"{pid} ({name})" for pid, name in parts[:60])
    return f"\n[3D model open] {title}. Parts: {listed}\n"


def ax_lines(elements: list[dict], max_items: int = 60) -> str:
    """The optional "[screen elements]" list: #id role "label" @ x,y (pointing.ax_in_prompt).

    Calls: nothing. Needs: element dicts already converted to model coordinates by turn.py.
    """
    rows = []
    for e in elements[:max_items]:
        label = e.get("title") or e.get("description") or e.get("value") or ""
        rows.append(f"#{e['id']} {e['role_short']} \"{label[:40]}\" @ {e['x']},{e['y']}")
    return "\n[screen elements]\n" + "\n".join(rows) + "\n" if rows else ""


def user_said(text: str) -> str:
    """The "[user said] ..." transcript line. Calls: nothing. Needs: the STT transcript."""
    return f"\n[user said] {text.strip()}"

