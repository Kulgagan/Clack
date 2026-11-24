# Phase 6 report: agents

Date: 2026-11-23. Agents are **off by default** (Home > Settings > Agents).

## What was built

**Jobs** (`brain/sidekick_brain/agents/loop.py`):
- **Starting a job:** `[AGENT:task]` from talk mode (the system prompt gains the agent rule only while agents are on), or a typed question starting with "agent,".
- **Job shape:** each job has its own conversation, a working folder `~/Sidekick/Jobs/<job_id>/` and a status card in the shell: a live step log, a Stop / Retry button and a follow-up box (`job.update` / `job.control`).
- **Tool loop:** OpenAI-style tool calling with the `agent` role.
  - On MLX the Qwen3.5 template renders the tools and the `<tool_call><function=...>` output is parsed.
  - On the OpenAI-compatible engine native `tools` are used, with an XML fallback.
- **Speed:** the end of each prompt is checkpointed, so every step only prefills the new assistant and tool messages.
- **Talk priority:** the loop waits while a talk turn is active.
- **Limits:** 40 tool calls, 20 minutes. A job waiting on an answer stops after 20 minutes and can be resumed with Retry.
- **Results:** a result card, plus a spoken one-liner when you are not mid-turn.
- **`agents.quality_when_idle`:** after 2 minutes idle, swaps to the 27B for the job and back afterwards. The swap is refused under memory pressure.

**Tools** (`agents/tools/builtin.py`, tiers from Section 17.2):

| Tool | Tier |
|---|---|
| `screenshot()` (image + clickable element list with ids), `ax_find(query, role)` | auto |
| `read_file`, `list_dir` (allowed folders only) | auto |
| `write_file` (allowed folders; overwriting an existing file is "always ask"), `make_folder` | ask |
| `applescript(script)` | auto for reads, ask for writes, always for send / delete / invite / submit / purchase |
| `add_reminder(title, due, notes, list)`, `create_note(title, body)` | ask |
| `list_reminders()`, `calendar_today()` | auto |
| `shell(cmd)` (job folder, 60 s, deny list: `rm -rf /`, `sudo`, `curl | sh`, `mkfs`, `dd`, fork bombs, ...); `rm` / `mv` are "always ask" | ask |
| `click(target_id or x,y)`, `type_text`, `key`, `scroll` (drive mode) | ask once per job |
| `web_fetch(url)` (only when enabled) | ask |
| `mcp__<server>__<tool>` from `agents.mcp_servers` (stdio or streamable HTTP) | per server, default ask |

Reminders, notes and calendar reads use dedicated AppleScript templates with locale-independent dates, so the model never has to write AppleScript for the common cases.

**Permission gate** (`agents/permissions.py`, unit tested):
- `permission.request` shows Allow once / Always allow (this job) / Not now. "Always" is not offered for destructive or outward actions.
- Voice answers: hold the talk chord and say yes, allow, always or no. A pending question takes priority over a talk turn, so a one-word "yes" works, and answering is not logged as a turn.
- A declined request stays declined for 30 minutes for the same tool and target.

**Drive mode** (`shell/Sidekick/Control/`):
- **Prefers AX:** `AXUIElementPerformAction(kAXPressAction)` and setting values, without moving your cursor.
- **Fallback:** CGEvent mouse and keyboard events marked `eventSourceUserData = 0x51DE`.
- **Visible:** the buddy flies to each target first.
- **Safety:** an element id is only trusted if the element is still where the agent saw it, otherwise the click falls back to the point. Coordinate clicks are zoom-refined first.
- **Kill switch:** Esc, the talk chord or any physical (unmarked) mouse movement over 5 pt stops the session, releases held keys, stops the job and says "Okay, you've got it."

**Routines** (`agents/scheduler.py`):
- **Creating one:** "every Tuesday and Thursday at 5, summarize my reminders" becomes `{cron, task, title, when}` through a JSON-constrained call (validated with APScheduler, with one repair round).
- **Confirmation:** Sidekick asks "I'll summarize my reminders every Tuesday and Thursday at 5 pm. Okay?" and a spoken yes or no answers it.
- **Storage and scheduling:** stored in `routines.json`, scheduled with APScheduler while the app runs. Missed runs coalesce into one catch-up run within 12 hours (for example after sleep).
- **Failures:** a routine pauses after 3 consecutive failures (offline failures do not count) and tells you.
- **Managing:** Home > Routines and jobs, where you can run now, pause, resume or delete.

## Measurements

`bench/agent_smoke.py` runs the scenarios with the real 9B, the real system prompt, tool schemas and tool-call parsing, but simulated tool results (nothing touches Reminders, Notes or the Desktop):

| Scenario | Result | Model steps | Time |
|---|---|---|---|
| "Add a reminder to call the dentist tomorrow at 10" | **pass**: `add_reminder(title="Call the dentist", due="2026-11-24T10:00")`, then a one-sentence summary | 1 tool call | 14 to 23 s |
| "Make a folder on my desktop with three markdown files summarizing this page" (allowed folders include ~/Desktop, simulated screenshot of an article) | **pass**: `screenshot`, `make_folder ~/Desktop/Octopus_Summary`, three `write_file ....md` | 5 tool calls | 80 s |
| Routine: "every Tuesday and Thursday at 5, summarize my reminders" | **pass**: cron `0 17 * * 2,4`, "every Tuesday and Thursday at 5 pm" | 1 JSON call | |

The routine scenario first failed: asked to write cron directly, the 9B produced `0 5 1,3 1-12 2,4` (5 am, plus the 1st and 3rd of each month). The model now only extracts the days and the time as spoken, and code builds the cron; "at 5" without am or pm resolves to 5 pm (hours 1 to 6 are read as afternoon), covered by unit tests.

Also fixed after measurement: a job whose final reply says it could not finish now counts as failed (so routines can reach their 3-failure pause), and the end of each prompt is checkpointed so a tool-loop step only prefills what is new instead of re-reading the 2,000-token system prompt and tool list.

Not measured here: drive mode and the AppleScript tools against the real apps (they need the owner's permissions and would change real data).

## Deviations

- The 9B runs the agent role with thinking **off**. The doc asks for low/medium reasoning, but Qwen3.5 has no effort setting and full thinking at about 14 tok/s would add minutes per step. On the 27B (Ollama) the agent role uses `reasoning_effort: low`.
- Default allowed folders stay `["~/Sidekick"]` as in the doc. The Desktop acceptance test needs `~/Desktop` added in Home > Settings > Agents.
- **Phase 6b (personas) is not implemented.** It is optional in the doc.

## Manual acceptance checks (owner)

1. Turn agents on. Say "Add a reminder to call the dentist tomorrow at 10". One permission prompt appears; allow it, and the reminder appears in Reminders.
2. Add `~/Desktop` to the allowed folders. Open a web page and say "Make a folder on my desktop with three markdown files summarizing this page". It asks before creating the folder and each file.
3. Say "Turn on Night Shift" with drive mode allowed. It should use AX presses in System Settings; moving the mouse must stop it instantly with "Okay, you've got it."
4. Say "every day at 9, list my open reminders" and answer "yes". In Home > Routines, Run now works. To test the 3-failure pause, temporarily make the task impossible (for example "read the file /nonexistent/x.txt") and use Run now three times.
