# Clack audit

*2026-11-25, at commit 5f898c2 ("text popups gone"). Nothing in the app was changed; this file is the only output.*

## Verdict

Clack is in good shape for daily use on this Mac. Both test suites pass (297 Python tests, 34 Swift tests),
the shell builds with no warnings, and the speed work from fixes.md entries 11 to 17 holds up in the
real logs.

The audit found **4 bugs worth fixing soon**, all in how a turn is cancelled or started:

1. Pressing **Esc, or the talk keys again, while the spinner shows** does not stop the reply. Clack answers anyway, and a re-asked question can end up answered without its screenshot.
2. **Esc during the last moment before the first word** flashes a red buddy and an empty error bubble.
3. **Talking while the models are still loading** shows a raw Python error (`'NoneType' object has no attribute 'open_conversation'`) in the error bubble.
4. **Letting go and pressing again quickly** makes the new turn wait up to ~5 s for the old turn's screenshot to finish loading.

The biggest easy speed win is **0.5 s off every brain start and crash restart** (add `--frozen` to the `uv run` command).

The code is clean overall. There is little dead code left after entry 12. The main readability cost is
one 242-line function in `turn.py` and boilerplate in the docstrings.

---

## How this was checked

- Read every brain module that runs in a normal turn (`turn.py`, `server.py`, `runtime.py`, `pointing.py`,
  `llm/mlx_engine.py`, `llm/engine.py`, `mlx_worker.py`, `tts/*`, `stt/*`, `dictation/*`, `memory/*`,
  `settings.py`, `home_api.py`, `hub.py`, `sysinfo.py`, `parse/tags.py`, `prompt/builder.py`, `vision/*`,
  the diagram and 3D managers). Skimmed the agents package (off by default). Read the shell's turn path:
  `TurnController`, `OverlayManager`, `BrainClient`, `BrainProcess`, `EventTap`, `MicCapture`,
  `ScreenCapture`, `ScreenText`, `AXSnapshot`, `AXHelpers`, `FocusedElement`, `TextInserter`, `BuddyPanel`,
  `HomeWindow`.
- Ran `uv run pytest` (297 passed) and `swift test` with the Command Line Tools flags (34 passed, 0 warnings).
- Ran `ruff` with extra rule sets (no cache written) to look for real bugs among the style hits.
- Reproduced the interrupt bugs with a throwaway script. It drives the real `TurnOrchestrator` with the
  fakes from `brain/tests/test_interrupt.py` and lives in the session scratchpad, not in the repo.
- Read the real `~/Library/Logs/Clack/brain.log`, `metrics/turns.jsonl` and `conversations/`.
- Timed the suspicious spots (the `uv run` start, subprocess calls, tokenizer decode, JPEG encode, the shell's idle CPU).

Each finding says whether it was **verified** (reproduced or seen in your logs) or found **by reading the code**.

---

## Bugs

### 1. Esc, or pressing the talk keys again, while Clack is "thinking" doesn't stop the reply. HIGH, verified

**What happens.** After you let go, the spinner shows while the transcript finishes and the reply waits
for the screenshot to finish loading. Your metrics show that wait is 3 to 6 s for short questions (the
screenshot takes about 5.5 s to read after the keys go down). During that window:

- **Esc** clears the overlays in the shell, but the brain ignores it. The reply is generated and spoken anyway.
- **Pressing the talk keys again** starts a new turn while the old reply keeps going. The old answer is
  spoken over the new question. The old reply also writes into the shared conversation without the conversation lock,
  so the new turn's screenshot waits for the old reply to finish generating. Then the old turn's
  history commit rolls the conversation back, which can leave the new question answered **without its
  screenshot**. (That last part is from reading the code; the stray reply itself is verified.)

**Why.** `interrupt()` (`brain/clack_brain/turn.py:555`) only acts on `self.replying`, which is set when
generation starts (`turn.py:850`). Before that point nothing is "replying". `on_turn_begin` marks the old
turn cancelled (`_abandon`, `turn.py:595`), but `_reply` (`turn.py:657`) never checks `t.cancelled` after
its waits, so it carries on into `_generate`.

**Reproduced.** The scratch script output:
```
[Esc while thinking] generate called 1x, sentences sent after Esc: 3
[new chord while thinking] abandoned turn cancelled=True, still sent 3 sentences
```

**Fix sketch (small, turn.py only).** In `interrupt()`, when nothing is replying yet but the current turn has
ended and its `gen_task` is running, mark that turn cancelled. In `_reply`, return quietly if `t.cancelled`
after each `await` (transcript, `prep_task`, `shot_task`, the stroke crop) and right before `_generate`.
Nothing else changes.

### 2. Esc in the last fraction of a second before the first word shows an error. MEDIUM, verified

**What happens.** If the interrupt lands while the final prompt (screen line plus transcript, about 0.2 to
0.8 s) is being read, the buddy turns red and an **empty** error bubble shows for 4 s.

**Why.** `MLXEngine._prefill` raises `GenerationCancelled` when the cancel flag is set
(`llm/mlx_engine.py:502` and `:536`). `extend()` and `prefill_ahead()` catch it, but `generate()` does not.
It reaches `_run_reply` (`turn.py:611`) as an ordinary exception: it logs "turn failed", sends
`ErrorMsg(code="turn_failed", message="")` (the exception has no text) and status `error`. The shell shows
every error other than `secure_field` with `showError` (`TurnController.swift:385`).

**Reproduced.** `errors sent: [('turn_failed', '')], statuses: ['thinking', 'error', 'idle']`

**Fix sketch.** Treat `GenerationCancelled` like `asyncio.CancelledError` in `_run_reply` (or in `_generate`
when `t.interrupted` is set).

### 3. A talk turn while models are loading shows a raw Python error. MEDIUM, verified in your log

**What happens.** `brain.log`, 2026-11-24 01:08:17:
```
ERROR clack_brain.turn: turn failed
AttributeError: 'NoneType' object has no attribute 'open_conversation'
```
The shell first shows "Models are still loading." and then this raw message in the error bubble.

**Why.** `on_turn_begin` (`turn.py:355`) sends `models_loading` but still starts `_prepare_for_turn`. That calls
`ensure_conversation` with no talk engine loaded yet (`turn.py:250-256`). The same failed task is also awaited
by the screenshot task, whose exception is then never retrieved (asyncio warns about it).

**Fix sketch.** When the models aren't ready, send `models_loading` and abandon the turn (talk/type modes),
or make `ensure_conversation` return early when the engine is `None`.

### 4. A dropped turn's screenshot keeps loading and holds up the next turn. MEDIUM, by reading the code

**What happens.** You press the keys, let go without saying enough (or cancel), and press again within a
few seconds. The new turn waits for the old screenshot's prefill (up to ~5 s) before it can start
reading its own.

**Why.** The screenshot prefill runs inside `self._conv_lock` (`turn.py:420-428`). `_abandon` (`turn.py:595`)
neither cancels it nor calls `engine.cancel()`, and the next turn's `_prepare_for_turn` needs the same lock
(`turn.py:334-336`). The old work is only reused if the new screenshot is pixel-identical. Captures include
the cursor (`showsCursor = true`), so in practice it is thrown away.

**Fix sketch.** In `_abandon`, call `engine.cancel(conv)` if that turn's prefill is still running. MLX stops at the
next 128-token chunk, and `extend()` already handles the cancellation quietly.

### 5. Long conversations rebuild the whole history after every turn. MEDIUM, latent

**What happens.** Once a conversation passes 20 turns (`conversation.history_turns`) or about 6,000
history tokens, every turn's history commit rolls back to the end of the system prompt and re-reads
**all** of the history (`_commit_history`, `turn.py:298-318`). That is roughly 2,000 to 4,000 tokens at
about 150 to 200 tokens/s, so 10 to 25 s. The next turn waits for it before its screenshot can load
(`turn.py:326-330`).

**Your use so far:** the longest conversation is 12 turns (conversations reset after 10 idle minutes),
so this hasn't hit yet.

**Options (your call: each changes slightly what the model sees).** Trim several old turns at once
(for example back to 15 when it reaches 20), so a rebuild happens every 5 turns instead of every turn.
Or let a new turn cancel a running rebuild and redo it later.

### 6. A frozen app in front can freeze Clack when you press the keys. LOW-MEDIUM, by reading the code

`AX.focusedElement()` (`shell/Clack/AX/AXHelpers.swift:103`) asks the system-wide Accessibility element with
the default 6 s timeout. It runs on the main thread at every turn start (`FocusedElement.swift:25`) and as
the fallback in `TextInserter.insert`. If the front app is beachballing, the shell stops for up to 6 s.
The hotkey listener also runs on the main thread, so key releases can be missed. Entry 11 fixed the same
problem for the window title read.
**Fix:** `AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 0.25)` once at launch (this sets the
default for every element).

### 7. Spoken lines outside a reply raise an error in the brain. LOW, by reading the code

`AudioPlayer` has a single `on_segment_start` callback (`tts/player.py:54`), and the last reply's
`SpeechPipeline` keeps it. `Brain.speak()` (`server.py:173-182`) queues audio tagged `"speak"`, so that
old pipeline calls the turn's `on_start("speak")`, which does `max(int, "speak")` and raises `TypeError` in an
event-loop callback (logged, but the line still plays).
You can hit this with default settings: type "agent, ..." while agents are off. That path also creates the
`AgentManager` (routine scheduler, MCP connect) although agents are disabled (`turn.py:676-681`).
**Fix:** ignore non-integer tags in `SpeechPipeline._segment_started` (`player.py:309`), and answer "agents are
off" without creating the manager.

### 8. The British voices use American pronunciation. LOW, verified in your log

Home offers `bf_emma`, `bf_isabella`, `bm_george` and `bm_lewis`, but `KokoroTTS` always uses `lang_code="a"`
(`tts/kokoro.py:51`). `brain.log`: "Language mismatch, loading bm_lewis voice into American English pipeline".
**Fix:** use `lang_code="b"` for voices starting with `b`. Those four voices would sound different, which is the point.

### 9. The shell forgets the focused field on every ~31st turn. LOW, by reading the code

`beginTurn` adds the new turn to `focusedByTurn` and then calls `trimFocusedCache()`, which clears
everything once there are more than 30 entries, including the turn just added
(`TurnController.swift:179-180, 309-311`). That turn's insertion falls back to whatever is focused at the
time, which is usually the same field.
**Fix:** trim before adding, or drop only the oldest entries.

### 10. Background tasks without a reference. LOW, ruff RUF006

`asyncio.ensure_future(...)` results are dropped in `server.py:202, 204, 208` and `turn.py:809, 812, 819, 824`,
and in `release()`'s done-callback (`turn.py:899`). asyncio only keeps weak references to tasks, so one can be
garbage-collected before it runs. If that hit a `speech.sentence_start`, that sentence's points would wait
until the reply ends. Rare.
**Fix:** keep them in a set and discard each when done (the pattern `dictation/flow.py:44` already uses).

### 11. Daily summaries have never been written on this Mac. LOW, verified

`daily/` is empty although 2026-11-24 has conversations, and `brain.log` has no "daily summary" line. Summaries
only run after 30 idle minutes inside one brain run, or when a run crosses midnight
(`memory/summarize.py:97-102`). With frequent restarts neither happened.
**Option:** also run the check once shortly after startup, when the models are ready and nothing is happening.

### 12. Smaller ones

- **Agents, idle swap to Quality** (off by default): `_maybe_quality` (`agents/loop.py:481`) calls
  `switch_profile`, which leaves the warm-up step for the caller. Nothing then finishes it, so the menu bar can stay on
  "Warming up" until the next status message. `server.change_setting` does finish it.
- **Agents, drive kill:** `_killed` (`agents/loop.py:322`) resolves *every* pending shell request with a
  `DriveResult`, including a screenshot request that is waiting for a `CaptureResult`.
- **Home History:** `/api/conversations?day=` is joined into a path unchecked, and `date.fromisoformat` runs
  after the files are read, so a bad value gives a 500 (`home_api.py:138-151`). The token and localhost limit
  the risk.
- **Crash on no display:** `Displays.forTurn()` force-unwraps `geometry().first!` (`Displays.swift:46`). This can
  only crash if a turn starts during a moment with no screens (for example lid closing with no external monitor).

---

## Delays (speed)

| # | Where | Cost | Fix | Changes output? |
|---|---|---|---|---|
| D1 | `uv run` at every brain start (`BrainProcess.swift:105`) | **0.50 to 0.54 s** per start and crash restart (measured); 0.02 s with `--frozen` | add `"--frozen"` to the args | No (run `uv sync` yourself after changing dependencies) |
| D2 | Dropped turn's screenshot prefill (bug 4) | up to ~5 s on a quick re-press | cancel it in `_abandon` | No |
| D3 | History rebuild past 20 turns (bug 5) | 10 to 25 s of background prefill per turn | trim in steps | Slightly (history contents) |
| D4 | Big circle: screen line not read ahead (`turn.py:514`) | ~0.2 s at release on circled turns | also `prefill_ahead` when the stroke parts are text only | Same bf16 rounding noise entry 11 accepted |
| D5 | Speech-to-text sometimes slow after release | 5.5 s and 6.2 s in 2 of your last 14 talk turns (17:19:45, 19:37:56), against 0.35 to 0.9 s normally | measure first (below) | No |
| D6 | Zoom waits behind long side calls (`mlx_engine.py:969`) | the zoom correction is lost while a summary, 3D model or agent step runs on the 9B | put the lock wait inside the timeout, or give zoom its own side cache | No |
| D7 | Dictation: cleanup prompt warmed, then changed (`dictation/flow.py:76` vs `:141`) | ~20 to 40 tokens re-read on the 2B when a learned word was used (your dictionary is empty now) | compute the vocab list once per dictation | Word order in the prompt |
| D8 | `/api/state` runs 5 subprocesses on the event loop every 3 s while Home is open (`home_api.py:80`, `sysinfo.py:87`) | ~10 ms per poll (measured) | `asyncio.to_thread`, cache `hw.memsize` | No |
| D9 | Buddy's 60 Hz timer always on, moves the window every frame (`BuddyPanel.swift:54, 119`) | 0.7% CPU idle, ~9 wakeups/s (measured on the running app) | skip `place()` when the position hasn't changed | No |
| D10 | Event tap listens to every mouse move (`EventTap.swift:44`), only needed in drive mode | small main-thread cost | add mouse events to the mask only while driving | No |
| D11 | Paste saves every clipboard type's data first (`TextInserter.swift:77`) | a large copied image can stall the main thread | skip very large or promised types | Clipboard restore could skip exotic types |

**About D5.** The slow speech-to-text isn't explained by the code. Speech jobs have top priority, but the MLX
worker can't interrupt a job that's already running. The longest such jobs are the vision tower pass over a
screenshot and 128-token prefill chunks (about 0.6 to 0.9 s each). During this audit macOS memory pressure was
**warn** (`kern.memorystatus_vm_pressure_level` = 2). So the likely cause is the speech model's weights being
paged out (entry 11 noted the weights aren't wired). Before changing anything, log how long each audio-priority job waits
in `MLXWorker` (submit to start) and how long it runs.

**Checked and fine:**
- **Prompt cache on disk works.** Launches with an unchanged prompt reused 1,777 to 2,189 tokens (15:28, 15:33, 17:13).
  Every miss came right after a system-prompt edit, which changed L1's size, so it was correctly thrown away.
  Note that L1 grew from 1,915 to about 2,300 tokens with fixes 14 and 16, so a cache miss now costs about 12 s at startup.
- **Re-decoding the whole reply on every token** (`mlx_engine.py:875`): 41 ms in total for an 800-token reply,
  0.6 s for 3,000. Not worth changing.
- **JPEG-encoding the model image on the event loop:** 1 to 3 ms.
- **Home polling stops when its window is closed** (13 polls in a two-hour session).
- **Audio stalls:** all 10 "audio output stalled" warnings in the log are from before fixes 13 and 15. There have been none since.
- **ruff B023** in `diagram/layout.py:204` is a false positive (the closure is used inside the same iteration).

---

## Simplifying the code (no behaviour change)

Ranked by how much easier the code gets to read. None of these change what Clack does. The first four are
covered by the existing replay tests in `tests/test_pointing.py` and `tests/test_speech.py`.

1. **Split `_generate` into a small class** (`turn.py:839-1080`, 242 lines). It holds 6 nested functions and
   5 one-item lists used as mutable variables (`final_last`, `last_pointed`, `last_chunk`, `auto_due`,
   `dropped_diagram`), next to plain `nonlocal`s. A `ReplyStream` class with these as attributes and
   `emit_chunk` / `auto_point` / `handle` / `release` as methods keeps the logic line for line and is much
   easier to follow and test.
2. **One counter helper.** `t.metrics[k] = t.metrics.get(k, 0) + 1` is written 10 times (`turn.py` ×4,
   `pointing.py` ×6). Replace with `Turn.count(k)`.
3. **One "wait for the reply to wind down" helper.** The same 3-second `wait_for(shield(gen_task))` block
   appears twice in `interrupt()` (`turn.py:567` and `:589`).
4. **One caption-pacing helper in `SpeechPipeline`.** `on_start(idx)` followed by a reading-time sleep is written
   3 times (`tts/player.py:302, 356, 373`), and `_outstanding += 1` / `-= 1` in the captions-only branch does nothing.
5. **`type("C", (), {"idx": 0, "text": ""})()`** (`turn.py:1069`) can be `Chunk(0, "")` from `tts/chunker.py`.
6. **Shared `Runner` / `default_runner`.** `stt/base.py:21-29` and `tts/base.py:18-26` are identical.
7. **Dead or stale bits:**
   - `HistoryTurn.extra` (`prompt/builder.py:188`) is never read.
   - `ParsedTag.title` / `body` (CARD parsing, `parse/tags.py:420-421, 492-497`) is only read by a test now that talk replies drop cards.
   - `except (SceneInvalid, Exception)` (`scene3d/manager.py:70`) can be `except Exception`.
   - `__import__("datetime")` inline (`home_api.py:149`) can be a normal import.
   - The comment in `_split_numbers` still says "more numbers than expected is fine for boxes?" (`parse/tags.py:456`).
   - The empty `ui.card_closed` branch (`server.py:307`) could go.
   - There are 60 `# noqa` comments that no longer suppress anything (ruff RUF100).
   - Your `settings.toml` still has `zoom_refine = false` under `[pointing]`. That key was renamed to `zoom` in f28d978, is
     ignored, and stays only because settings never drop unknown keys.
8. **Docstring boilerplate.** 3,449 of the brain's 13,428 lines (26%) are docstrings, and 585 of those
   phrases are "Calls: nothing." or "Needs: nothing.". Dropping only the phrases that say nothing (keeping
   every real Calls/Needs line) removes several hundred lines without losing information. You chose this
   style on purpose (commit e79a892), so only do it if you want to.
9. **Mechanical lint fixes** (126 ruff auto-fixes: quoted annotations, `typing` imports that have newer homes, the
   `asyncio.TimeoutError` alias). These are cosmetic.
10. **`home_api.mount`** is one 222-line function holding every route. A FastAPI `APIRouter` would split it, but the payoff is low.

**Not recommended for removal:** the 3D model code and the agents package are the largest opt-in parts,
but they are features (off by default), not dead code. Same for `bench/` and `bench/results/`, which the
reports cite.

---

## Suggested order

1. Bugs 1 to 3: all small, all in `turn.py` (plus a test each, in the style of `tests/test_interrupt.py`).
2. D1 (`--frozen`): one line in `BrainProcess.swift`.
3. Bug 4 and bug 6.
4. The instrumentation for D5, then decide about wiring the weights.
5. Simplification items 1 to 6, in their own commit, checked with the replay tests.

Still unverified from the README, and not testable from here: pointing accuracy on real screens, dictation
with a real voice, agents against real apps, and daily summaries.
