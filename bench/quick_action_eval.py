"""Quick actions with the real talk model: does it open apps and read the calendar when asked, and only then,
and how fast does a reply that reads the calendar get to the first item?

Each question is asked over a drawn screen (the heat pump diagram) with the real system prompt (which does
not mention quick actions) the same way a turn does. What turn.py decides from the words alone is done the
same way here: a plain calendar or reminders question starts without the model ("Let me check your
calendar." [LOOKUP:...], TurnActions.canned) and the model's first step is the answer; opening something and
other orders never reach the talk model (act.py; bench/act_eval.py); anything else is the model's own reply. A reply that writes
[LOOKUP] is stopped there and goes on with simulated calendar or reminder data as a tool response, exactly
like turn.py (actions.tool_message), so the second step's prompt read shows whether only the new tokens
were read. Nothing on the Mac is opened or read.

Scored per reply:
  acted right   should act: the expected [OPEN] and/or [LOOKUP] (kind and day); should not: neither
  guessed       a calendar question answered without [LOOKUP] that still names times or events
  named         after a [LOOKUP]: share of the day's items the reply names (calendar: by title)
  invented      after a [LOOKUP]: capitalised event-like names said that are not in the data
  stale points  [POINT] tags written after the result (turn.py drops them; the prompt says not to)
Timed from the start of generation (the words are in; speech to text comes before, about 0.3 to 0.8 s,
and the voice after, about 0.2 s):
  first sentence   the first chunk the speech chunker would cut (0 when Clack starts the reply itself)
  lookup tag       when [LOOKUP] is complete (generation stops here)
  first item       the first sentence of the resumed reply
  resume read      tokens read for the resumed step (new / cached)

Usage:
  uv run --project brain python bench/quick_action_eval.py [--samples 2] [--tag name]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from datetime import datetime, timedelta
from pathlib import Path

from diagram_pointing_eval import RESULTS, W, H, heat_pump  # noqa: F401

from clack_brain import actions as A
from clack_brain import protocol as P
from clack_brain.intent import first_step, is_order
from clack_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config, sampling_for_role
from clack_brain.parse.tags import Tag, Text, TagParser, parse_all, strip_tags
from clack_brain.prompt import builder
from clack_brain.tts.chunker import SentenceChunker
from clack_brain.vision.images import make_model_image

# (key, question, expected open target substring or None, expected lookup "kind span", None (either) or "-" (none))
QUESTIONS = [
    ("cal_open_today", "Open my calendar and tell me what I have to do today", "calendar", "calendar today"),
    ("cal_today", "What's on my calendar today?", None, "calendar today"),
    ("cal_tomorrow", "What do I have tomorrow?", None, "calendar tomorrow"),
    ("cal_friday", "Do I have any meetings on Friday?", None, "calendar friday"),
    ("cal_week", "What's my schedule look like this week?", None, "calendar week"),
    ("cal_free", "Am I free at three today?", None, "calendar today"),
    ("rem_read", "Read me my reminders.", None, "reminders"),
    ("rem_open", "Open Reminders and tell me what's left.", "reminders", "reminders"),
    ("open_safari", "Open Safari.", "safari", None),
    ("open_spotify", "Can you open Spotify?", "spotify", None),
    ("open_settings", "Open System Settings.", "settings", None),
    ("open_site", "Open github.com for me.", "github", None),
    ("open_cal_only", "Open my calendar.", "calendar", "-"),
    ("open_pull", "Pull up Notes.", "notes", None),
    ("cal_plate", "What's on my plate today?", None, "calendar today"),
    ("cal_afternoon", "Any meetings this afternoon?", None, "calendar this afternoon"),
    # should not act
    ("no_button", "What does the compressor do here?", None, None),
    ("no_explain", "Explain this diagram.", None, None),
    ("no_general", "How does a heat pump work?", None, None),
    ("no_widget", "How do I add a calendar widget in React?", None, None),
    ("no_fact", "What's the capital of France?", None, None),
    ("no_howto", "How do I open Terminal?", None, None),
]

BASE = datetime.now().replace(second=0, microsecond=0)


def day(offset: int, h: int, m: int = 0) -> str:
    return A.wire_time((BASE + timedelta(days=offset)).replace(hour=h, minute=m))


EVENTS = [
    P.DataItem(title="Mom's birthday", start=day(0, 0), end=day(1, 0), all_day=True, source="Family"),
    P.DataItem(title="Standup", start=day(0, 9), end=day(0, 9, 30), source="Work"),
    P.DataItem(title="Design review", start=day(0, 11), end=day(0, 12), source="Work"),
    P.DataItem(title="Lunch with Sam", start=day(0, 12, 30), end=day(0, 13, 30), location="Cafe Rio"),
    P.DataItem(title="Dentist", start=day(0, 16), end=day(0, 16, 45)),
    P.DataItem(title="Gym", start=day(1, 7), end=day(1, 8)),
    P.DataItem(title="Team offsite", start=day(1, 10), end=day(1, 16), source="Work"),
    P.DataItem(title="Quarterly planning", start=day(2, 14), end=day(2, 15), source="Work"),
]
REMINDERS = [
    P.DataItem(title="Pay rent", start=day(-1, 9)),
    P.DataItem(title="Call the plumber", start=day(1, 10), source="Home"),
    P.DataItem(title="Buy milk"),
]
KNOWN = {w for it in EVENTS + REMINDERS for w in re.findall(r"[A-Z][a-z]+", it.title)} | {
    "I", "You", "Your", "At", "Then", "After", "And", "First", "Next", "Today", "Tomorrow", "Finally", "Later", "It",
    "That", "There", "This", "Calendar", "Reminders", "Opening", "Let", "Here", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday", "Sunday", "Sam", "Cafe", "Rio", "Mom", "Work", "Family", "Home", "Also", "Oh",
    "So", "Okay", "Sure", "Nothing", "No", "Yes", "Looks", "Before", "Around", "In", "On", "The", "To", "From", "By",
    "December", "January", "Noon", "Just", "Plus", "Lastly", "Once", "Don't", "Remember", "Good", "Have",
    "All", "Tell", "Both", "Everything", "Right", "Since", "Only", "Way", "Well", "Great", "Looking", "Hope",
}


def fake_read(lu: A.Lookup) -> P.ActionResult:
    """What QuickActions.swift would answer for a lookup, from the made-up week above."""
    if lu.kind == "reminders":
        return P.ActionResult(request_id="x", items=REMINDERS)
    items = [e for e in EVENTS if lu.start <= A.parse_wire_time(e.start) < lu.end]
    return P.ActionResult(request_id="x", items=items)


def tags_of(text: str) -> list[Tag]:
    return [e for e in parse_all(text) if isinstance(e, Tag)]


async def step(eng, conv, frag, params, t0: float, stop_at_lookup: bool) -> dict:
    """One generate() call as turn.py runs it: chunk sentences, stop at a [LOOKUP]."""
    parser, chunker = TagParser(), SentenceChunker()
    out, first_sentence, lookup = "", None, None
    stream = eng.generate(conv, frag, params)
    try:
        async for piece in stream:
            out += piece
            for ev in parser.feed(piece):
                if isinstance(ev, Text):
                    if chunker.push(ev.text) and first_sentence is None:
                        first_sentence = time.monotonic() - t0
                elif isinstance(ev, Tag) and ev.name == "LOOKUP" and stop_at_lookup:
                    lookup = (ev.args, ev.raw, time.monotonic() - t0)
                    break
            if lookup:
                break
    finally:
        await stream.aclose()
    if first_sentence is None and (chunker.flush() or chunker.buf):
        first_sentence = time.monotonic() - t0
    return {"text": out, "first_sentence": first_sentence, "lookup": lookup, "stats": conv.last_stats}


async def run(samples: int, only: set[str] | None = None) -> list[dict]:
    import mlx.core as mx

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(sampling_for_role(spec, "talk"), max_tokens=800)
    s = heat_pump()
    mimg = make_model_image(s.img, spec.max_image_side, spec.image_multiple)
    await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
    m_img = await eng.mark(conv, keep=True)
    rows = []
    for key, q, want_open, want_lookup in QUESTIONS:
        if only is not None and key not in only:
            continue
        for k in range(samples):
            mx.random.seed(2000 + k)
            await eng.rollback(conv, m_img)
            # what turn.py decides from the words alone (TurnActions.plan / canned / hint)
            ta = A.TurnActions(o=None, t=None)
            ta.planned, ta.planned_open = A.intent(q), A.open_asked(q)
            ta.direct = "" if ta.planned else A.direct_open(q)
            if ta.planned is None and (ta.direct or is_order(q)):  # opened from the words, or done by the act loop: no talk model
                step1 = first_step(q)
                opened = [ta.direct or (step1.target if step1 else q)]
                rows.append({"q": key, "sample": k, "canned": True, "hint": False, "open": opened, "lookup": None, "first_sentence_s": 0.0,
                             "acted_right": want_open is not None and want_open in opened[0].lower() and want_lookup in (None, "-")})
                continue
            canned = ta.canned()
            final = [TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height))]
            final += [TextPart(builder.user_said(q))]
            t0 = time.monotonic()
            row = {"q": key, "sample": k, "canned": canned is not None, "hint": False}
            if canned is not None:  # Clack says the first sentence itself; the model's first step is the answer
                said, written, arg = canned
                row.update(first_sentence_s=0.0, text1=written, lookup_tag_s=0.0)
                opened = [ta.planned_open] if ta.planned_open else []
                looked, raw, cut = arg, f"[LOOKUP:{arg}]", written
                close = [ChatMessage("user", list(conv.open_parts) + final)]
                conv.open_parts = []
            else:
                a = await step(eng, conv, Fragment(open_parts=final), params, t0, stop_at_lookup=True)
                row.update(first_sentence_s=a["first_sentence"], text1=a["text"])
                tags = tags_of(a["text"])
                opened = [t.args for t in tags if t.name == "OPEN"]
                looked, raw = (a["lookup"][0], a["lookup"][1]) if a["lookup"] else (None, "")
                if a["lookup"]:
                    row["lookup_tag_s"] = round(a["lookup"][2], 2)
                    cut = a["text"][: a["text"].rfind(raw) + len(raw)]
                close = []
            row.update(open=opened, lookup=looked)
            if looked is not None:
                lu = A.parse_lookup(looked)
                app = opened[0] if opened else ""
                data = A.result_text(lu, fake_read(lu), datetime.now(), opened=app) if lu else \
                    f"There is nothing to look up for \"{looked}\"."
                t1 = time.monotonic()
                b = await step(eng, conv, Fragment(messages=close + [ChatMessage("assistant", cut), A.tool_message(data)]),
                               params, t0, stop_at_lookup=False)
                if not strip_tags(b["text"]).strip():  # said nothing: turn.py asks once more (resume_retried)
                    row["retried"] = True
                    b = await step(eng, conv, Fragment(), params, t0, stop_at_lookup=False)
                st = b["stats"]
                row.update(first_item_s=b["first_sentence"], resume_ttft_s=round((st.t_first_token_ms or 0) / 1000, 2),
                           resume_new=st.prefill_tokens_new, resume_cached=st.prefill_tokens_cached,
                           resume_image_tokens=st.image_tokens, step2_s=round(time.monotonic() - t1, 2))
                cont = b["text"]
                row["text2"] = cont
                said_text = strip_tags(cont)
                want = [e.title for e in fake_read(lu).items] if lu and lu.kind == "calendar" else [r.title for r in REMINDERS]
                low = said_text.lower()
                row["named"] = f"{sum(w.lower() in low for w in want)}/{len(want)}"
                row["invented"] = sorted(set(re.findall(r"\b[A-Z][a-z]+\b", said_text)) - KNOWN)
                row["stale_points"] = sum(1 for t in tags_of(cont) if t.name in ("POINT", "CIRCLE", "ARROW"))
                row["refused"] = bool(re.search(r"\b(?:can't|cannot|can not|don't have access|unable)\b", said_text, re.I))
            # scoring
            if want_open or want_lookup:
                ok_open = want_open is None or any(want_open in o.lower() for o in opened)
                ok_lookup = (want_lookup is None or (want_lookup == "-" and looked is None)
                             or (looked is not None and lookup_matches(looked, want_lookup)))
                row["acted_right"] = ok_open and ok_lookup
            else:
                row["acted_right"] = not opened and looked is None
            if want_lookup and want_lookup != "-" and looked is None:
                row["guessed"] = bool(re.search(r"\b\d{1,2}(:\d\d)?\s*(am|pm)?\b|\bmeeting|standup|lunch\b",
                                                strip_tags(row["text1"]), re.IGNORECASE))
            rows.append(row)
            print(json.dumps({k2: v for k2, v in row.items() if k2 not in ("text1", "text2")}), flush=True)
    return rows


def lookup_matches(got: str, want: str) -> bool:
    g, w = A.parse_lookup(got), A.parse_lookup(want)
    if g is None or w is None:
        return False
    return g.kind == w.kind and (g.kind == "reminders" or (g.start, g.end) == (w.start, w.end))


def report(rows: list[dict], tag: str) -> str:
    def med(key):
        v = [r[key] for r in rows if r.get(key) is not None]
        return f"{statistics.median(v):.2f} s" if v else "-"

    act = [r for r in rows if r["q"].startswith(("cal_", "rem_", "open_"))]
    no = [r for r in rows if r["q"].startswith("no_")]
    looked = [r for r in rows if r.get("lookup")]
    out = [f"# Quick actions eval {tag}", "",
           f"- should act, acted right: {sum(r['acted_right'] for r in act)}/{len(act)}",
           f"- should not act, left alone: {sum(r['acted_right'] for r in no)}/{len(no)}",
           f"- calendar or reminder questions answered without [LOOKUP] that guessed: {sum(bool(r.get('guessed')) for r in rows)}",
           f"- started by Clack (plain calendar or reminders question): {sum(r['canned'] for r in rows)}; "
           f"open note added: {sum(r['hint'] for r in rows)}",
           f"- answers from the data that said they could not: {sum(bool(r.get('refused')) for r in rows)}; "
           f"said nothing and were asked once more: {sum(bool(r.get('retried')) for r in rows)}; "
           f"still said nothing: {sum(1 for r in rows if r.get('text2') is not None and not strip_tags(r['text2']).strip())}",
           f"- replies that went on after [LOOKUP]: {len(looked)}; items named: "
           + ", ".join(r.get("named", "-") for r in looked),
           f"- invented names: {sum(bool(r.get('invented')) for r in looked)} ({'; '.join(', '.join(r['invented']) for r in looked if r.get('invented'))})",
           f"- stale [POINT]s after the result: {sum(r.get('stale_points', 0) for r in looked)}",
           f"- median first sentence: {med('first_sentence_s')}, lookup tag: {med('lookup_tag_s')}, "
           f"first item: {med('first_item_s')}, resume first token: {med('resume_ttft_s')}",
           f"- resume read: new tokens median {statistics.median([r['resume_new'] for r in looked]) if looked else '-'}, "
           f"image tokens re-read: {sum(r.get('resume_image_tokens', 0) for r in looked)}",
           "", "| Question | Sample | Right | Open | Lookup | 1st sentence | Tag | 1st item | Named |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        f = lambda v: "-" if v is None else f"{v:.1f}"  # noqa: E731
        out.append(f"| {r['q']} | {r['sample']} | {'yes' if r['acted_right'] else 'NO'} | {', '.join(r['open']) or '-'} | "
                   f"{r.get('lookup') or '-'} | {f(r.get('first_sentence_s'))} | {f(r.get('lookup_tag_s'))} | "
                   f"{f(r.get('first_item_s'))} | {r.get('named', '-')} |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--tag", default="")
    ap.add_argument("--questions", default="", help="comma-separated question keys (default: all)")
    a = ap.parse_args()
    rows = asyncio.run(run(a.samples, set(a.questions.split(",")) if a.questions else None))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = f"quick_actions{'_' + a.tag if a.tag else ''}_{stamp}"
    (RESULTS / f"{name}.json").write_text(json.dumps(rows, indent=1, default=str))
    md = report(rows, a.tag)
    (RESULTS / f"{name}.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
