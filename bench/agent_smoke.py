"""Agent smoke test with the real talk model and simulated tool results.

Runs the Phase 6 scenarios through the same system prompt, tool schemas and
tool-call parsing the agent loop uses, but never executes a tool: results are
simulated, so nothing touches Reminders, Notes or the Desktop.

Usage: uv run --project brain python bench/agent_smoke.py
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from sidekick_brain.agents.loop import AGENT_SYSTEM
from sidekick_brain.agents.scheduler import ROUTINE_PROMPT, ROUTINE_SCHEMA, parse_routine_json
from sidekick_brain.agents.tools.builtin import builtin_tools
from sidekick_brain.llm.engine import ChatMessage, GenParams
from sidekick_brain.llm.factory import make_engine
from sidekick_brain.llm.profiles import load_models_config

PAGE = ("Screenshot of Safari (Octopus - Wikipedia). Visible text: The octopus is a soft-bodied, eight-limbed mollusc. "
        "Octopuses have three hearts and blue blood. They are highly intelligent and can solve puzzles. They change color "
        "using chromatophores for camouflage. Most species live less than two years and die after breeding.")


async def run_loop(eng, task: str, folders: str, fake: dict, max_steps: int = 10) -> tuple[list, str, float]:
    tools = builtin_tools()
    now = datetime.now()
    msgs = [ChatMessage("system", AGENT_SYSTEM.format(now=now.strftime("%A %Y-%m-%d %H:%M"), folder="~/Sidekick/Jobs/job_test",
                                                      folders=folders, example=now.replace(hour=10, minute=0).strftime("%Y-%m-%dT%H:%M"))),
            ChatMessage("user", task)]
    params = GenParams(temperature=0.6, top_p=0.8, top_k=20, max_tokens=1200)
    calls_made = []
    t = time.monotonic()
    final = ""
    for _ in range(max_steps):
        text, calls = await eng.chat_tools(msgs, [x.schema for x in tools.values()], params)
        msgs.append(ChatMessage("assistant", text, tool_calls=calls or None))
        if not calls:
            final = text
            break
        for c in calls:
            calls_made.append({"name": c.name, "args": c.arguments})
            result = fake.get(c.name, "ok")
            msgs.append(ChatMessage("tool", result(c.arguments) if callable(result) else result, tool_call_id=c.id))
    return calls_made, final, time.monotonic() - t


async def main() -> None:
    cfg = load_models_config()
    spec = cfg.models["qwen3_5_9b"]
    eng = make_engine(spec)
    await eng.load()
    out = {}
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    calls, final, secs = await run_loop(eng, "Add a reminder to call the dentist tomorrow at 10", "~/Sidekick",
                                        {"add_reminder": lambda a: f"Added reminder '{a.get('title')}' due {a.get('due')}"})
    first = calls[0] if calls else {}
    ok = (first.get("name") == "add_reminder" and "dentist" in str(first.get("args", {}).get("title", "")).lower()
          and str(first.get("args", {}).get("due", "")).startswith(f"{tomorrow}T10"))
    out["reminder"] = {"pass": ok, "calls": calls, "final": final, "seconds": round(secs, 1)}
    print(json.dumps(out["reminder"]), flush=True)

    files = {}
    calls, final, secs = await run_loop(
        eng, "Make a folder on my desktop with three markdown files summarizing this page", "~/Sidekick, ~/Desktop",
        {"screenshot": PAGE, "ax_find": "No element matches. Use screenshot.",
         "make_folder": lambda a: f"created {a.get('path')}",
         "write_file": lambda a: files.setdefault(a.get("path"), a.get("content", "")) and f"wrote {a.get('path')}"})
    md = [c for c in calls if c["name"] == "write_file" and str(c["args"].get("path", "")).endswith(".md")]
    on_desktop = all("Desktop" in str(c["args"].get("path", "")) for c in md)
    out["folder"] = {"pass": len(md) >= 3 and on_desktop, "calls": [c["name"] for c in calls],
                     "paths": [c["args"].get("path") for c in md], "final": final, "seconds": round(secs, 1)}
    print(json.dumps(out["folder"]), flush=True)

    now = datetime.now().strftime("%A %Y-%m-%d %H:%M")
    raw = await eng.complete([ChatMessage("system", ROUTINE_PROMPT + f" Now is {now}."),
                              ChatMessage("user", "every Tuesday and Thursday at 5, summarize my reminders")],
                             GenParams(temperature=0.2, top_p=0.8, top_k=20, max_tokens=200), json_schema=ROUTINE_SCHEMA)
    try:
        spec_r = parse_routine_json(raw)
        out["routine"] = {"pass": spec_r["cron"].split()[1] == "17" and spec_r["cron"].split()[4] in ("2,4", "TUE,THU", "tue,thu"),
                          "spec": spec_r}
    except ValueError as exc:
        out["routine"] = {"pass": False, "raw": raw, "error": str(exc)}
    print(json.dumps(out["routine"]), flush=True)
    p = Path(__file__).parent / "results" / f"agent_smoke_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    p.write_text(json.dumps(out, indent=1))
    print("saved", p)


if __name__ == "__main__":
    asyncio.run(main())
