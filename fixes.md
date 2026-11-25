# Fixes

A record of the changes made to Clack, newest last. Each entry says what was wrong or missing,
what changed, where, and how it was checked.

---

## 1. Busy spinner on the cursor while Clack is thinking

*2026-11-24, committed as `96b82cf` ("spinner")*

**Problem.** Only startup showed the busy look (the bright stroke running round the arrow's
outline, plus three shimmering dots). After you spoke, the cursor stayed on the listening glow
while your speech was transcribed, then showed dots with no spinner. Dictation had no busy state
at all.

**What changed**
- The thinking state now has the same spinner and dots as startup. Thinking keeps the arrow and
  dots in your chosen cursor color; grey is still reserved for startup, so grey means "not ready".
  Moving between thinking and loading keeps the animation running, only the color changes.
- The brain sends "thinking" the moment you let go of the talk keys, so the spinner covers
  transcribing too, and it runs until Clack starts speaking. Typed questions and 3D part clicks
  get it as well.
- Dictation shows the spinner while it transcribes and cleans up ("Transcribing..."), until the
  text is inserted. If anything fails there, it resets to idle so the spinner can't get stuck.

**Files**
- `shell/Clack/Overlay/BuddyCursorView.swift`: thinking and loading share the spinner, dots and
  dimmed outline.
- `brain/clack_brain/turn.py`: "thinking" is sent before transcription, not after.
- `brain/clack_brain/dictation/flow.py`: "thinking" during transcription and cleanup, with an
  idle reset on failure.

**Checked:** shell builds, brain tests and Swift tests pass.

---

## 2. The cursor walks through what it explains

*2026-11-24, not committed yet*

**Problem.** Clack could already point (`[POINT:x,y:label]` tags), but the prompt only described
pointing at buttons and fields, so it didn't walk you through a diagram part by part. A
multi-stop explanation also ran into two timing problems:
- When a sentence mentioned the next part ("...and on to the compressor."), the next point was
  pulled back into that sentence and instantly replaced the first one, so that stop was never seen.
- Two points in one sentence fired together, so you only saw the second.

**What changed**
- **Prompt:** a new "Explaining something on screen" section. When you ask how something on screen
  works (a diagram, chart, schematic, map, flowchart, figure, equation or code), Clack picks the 2 to
  5 parts that matter for your question, in the order the thing works, and gives each one a point
  and a sentence or two. Quick questions, single buttons and general questions about the topic
  (cost, history, advice) get a normal answer with one point or none. Explanations may run longer
  and use up to 6 visual tags instead of 4.
- **Brain:** a point only moves back into the previous sentence if that sentence has no point yet
  (`sentence_for_tag`).
- **Cursor:** each stop is held for at least 1 second before the cursor moves on, so two quick
  points are both seen. A point that arrives late, after the explanation has moved past it, is
  skipped. Agent drive mode still moves the cursor right away.

**Files**
- `brain/clack_brain/prompt/system_prompt.md`: the explaining section and limits.
- `brain/clack_brain/turn.py`: `sentence_for_tag`, visual tag cap raised from 4 to 6.
- `shell/Clack/Overlay/BuddyPanel.swift`: `visit()` queue with the 1 s hold.
- `shell/Clack/Overlay/OverlayManager.swift`: skips stale points.
- `brain/tests/test_tags.py`: 6 tests for which sentence a tag belongs to.

**Checked:** ran the real talk model (Qwen 3.5 9B) on a drawn heat pump diagram.
- "How does this heat my house?", "walk me through this diagram" and "explain how this works"
  gave 4 to 5 stops in flow order, nearly all on the right part.
- "What does the expansion valve do?" got one point; "thanks", "what's the title?" and "how long
  do these last?" got none.
- The cost question set off a tour in 1 of 4 runs.

**Known limits**
- The 9B varies from run to run. On the original prompt it also sometimes turned down general
  questions ("I can't answer that from this diagram").
- When a single-point answer puts its tag after all the text, the cursor can move a sentence or
  two late. This predates the change.
- The cursor timing between stops hasn't been watched in the running app yet.

---

## 3. Whatever the cursor points at is now spoken

*2026-11-25, not committed yet*

**Problem.** Things Clack pointed at were left out of the speech. The model often writes the tag
in place of the words ("notice the [POINT:x,y:linear line] going up"). Tags are removed before
speech, so the name went with it: "notice the going up."

**What changed**
- **Speech:** after each pointing tag, the brain checks the words around it. If the tag sits where
  a name should be (after "the", "to", "with", "labeled", "click" and similar, or as the subject of
  a sentence), the tag's label is spoken there. It waits for the next word first, so "the [POINT]
  linear line" doesn't come out as "the linear line linear line". Words that can also end a phrase
  ("later on", "as you can see") are treated carefully so nothing is added where it doesn't belong.
- **Prompt:** a rule, using the linear line example, that a tag never replaces the words.
- **Box-shaped points:** the model sometimes writes a box inside a POINT
  (`[POINT:428,536,428,609:Expansion valve]`). The parser used to read the label as
  `428,609:Expansion valve`, which would now have been read aloud. It now points at the box's centre
  with the real label, which also helps aim the cursor. Labels that aren't words are never spoken.
- **Captions:** the space a removed tag left before punctuation ("the compressor .") is cleaned up.
  This predates the change.
- **History:** the conversation history now stores what was actually said, so the model no longer
  sees its own past replies with gaps in them.
- **Prompt:** explanations cover everything in one reply, so they no longer end with "Tell me when
  you're ready for the next step."

**Files**
- `brain/clack_brain/parse/tags.py`: `InlineLabels`, the box-in-POINT parse fix and the
  punctuation cleanup.
- `brain/clack_brain/turn.py`: feeds reply text through `InlineLabels`; history uses the spoken text.
- `brain/clack_brain/prompt/system_prompt.md`: the two prompt rules above.
- `brain/tests/test_tags.py`: 25 reply cases (each streamed in 1, 3 and 7 character pieces), plus
  the box-in-POINT parse.

**Checked:** all 219 brain tests pass. Ran the real model on the heat pump diagram and on a linear
vs exponential growth chart. Every reply came out whole, for example "First, look at the Compressor
box at the top." and "The vertical axis is labeled Amount and...", with nothing doubled and nothing
added where it didn't belong.

**Known limits**
- This works from the surrounding words, not real grammar, so a rare odd phrasing could still leave
  a small gap. The label still shows in the bubble next to the cursor.

---

## 4. Pointing lands on the thing it means

*2026-11-25, not committed yet*

**Problem.** The cursor often landed just beside what it was talking about (13 to 30 pt off a box,
overshooting or undershooting a line), and sometimes on the wrong thing entirely. The model sees the
screen shrunk to 1024 px wide, about a third of Retina resolution, so its coordinates are coarse.
Snapping only worked for real app controls, not for diagrams, charts, PDFs or images.

**Measured first.** A new benchmark, `bench/diagram_pointing_eval.py`, draws five screens where
every part's position is known (a heat pump diagram, a growth chart, a cell diagram with leader
lines, a dense architecture flowchart, a code editor) and scores each pointing stage on the real
model. On 53 points from real explanations, the live pipeline put **19%** on the part; the model's
first guess was a median 118 pt off.

**What changed**
- **Snap to words on screen.** The shell now reads the text on every turn's screenshot with
  macOS's built-in Vision OCR (about 0.3 s, in the background, after the screenshot is sent) and
  sends it as a new `turn.screen_text` message. Points snap to matching words the same way they
  snap to app controls, so labelled boxes, axis labels and file names get exact positions.
- **Zoom in to aim.** When a point lands on no control and no word (a shape, a line, part of a
  picture), the brain re-asks the model on a close-up: a 640 px full-resolution crop around the
  point, shrunk to 384 px. That shrink keeps the accuracy of the full-size crop at half the cost.
  New setting `pointing.zoom`, on by default, replacing the old `zoom_refine`, which was off.
- **Zoom never makes a point late.** Each zoom races its sentence. If the sentence starts first,
  the grounded point shows right away and the zoomed one follows as a small correction, but only
  while that sentence is still playing. Zooms run at talk priority; at background priority the
  reply's own generation starved them until it was done, which made them useless.
- **Grounding is trusted.** The grounded point used to be thrown away when it was more than 400 pt
  from the model's first guess. That guess is the worst signal, and the gate threw away better
  points 4 times out of 6.
- **Code lines snap from a few lines away.** In code the model names the line itself
  ("for ev in parse_all(text):") but often lands a few lines off. A label that looks like code and
  almost exactly matches a line of on-screen text within 240 pt now snaps to that line. Plain names
  don't get this: on leader-line diagrams the name is written away from the part, and pulling the
  cursor to the word made those points worse in testing.
- **No duplicate points.** When the model points at the same part twice in a row (a tag before and
  after its words), the second is dropped, so it doesn't use up a grounding and a zoom.
- Fixed a bug found while doing this: the new OCR list was first given the same field name as the
  prompt's screen line (`Turn.screen_text`), which would have broken the prompt. Renamed to
  `screen_words`, and a test now guards it.

**Files**
- `shell/Clack/Capture/ScreenText.swift` (new): Vision OCR on the turn screenshot.
- `shell/Clack/App/TurnController.swift`: sends `turn.screen_text` after each screenshot.
- `shell/Clack/Core/Messages.swift`, `brain/clack_brain/protocol.py`, `protocol/gen_fixtures.py`,
  `protocol/fixtures/turn.screen_text.json`: the new message on both sides.
- `shell/Package.swift`: links Vision.
- `brain/clack_brain/turn.py`: screen words, snapping, the zoom race, late corrections, no gate,
  duplicate points dropped.
- `brain/clack_brain/llm/engine.py`, `llm/mlx_engine.py`: `GenParams.urgent` (talk priority).
- `brain/clack_brain/vision/snap.py`: the far match for code-like labels (`exact_match`).
- `brain/clack_brain/settings.py`, `home/home.html`, `config/settings.example.toml`, `README.md`:
  `pointing.zoom`.
- `brain/tests/test_pointing.py` (new, 6 tests), `brain/tests/test_vision.py` (3 snapping tests).
- `bench/diagram_pointing_eval.py`, `bench/ocr_boxes.swift` (new) and `bench/results/diagram_pointing_*`.

**Checked:** 229 brain tests and 26 Swift tests pass; the shell builds. Benchmarks on the real
talk model (Qwen 3.5 9B), reports in `bench/results/diagram_pointing_*`:

| Pipeline | On the part | Median miss |
|---|---|---|
| Before (53 points from real explanations) | 19% | 25 pt |
| After, with no time pressure (same 53 points) | 66% | 0 pt |
| After, live: zoom racing simulated speech (24 matched points) | 58% | 0 pt |

- Timing, live simulation: 30 of 30 points were shown when their sentence started (worst 0.2 s
  late). With zoom simply blocking the point, only 15 of 29 were on time and the worst was 23 s
  late, which is why it races instead.
- Per screen, live: flowchart 10/10 and heat pump 3/3 on the part. The cell diagram (1/6) and the
  code editor (0/3) are still weak. The code-line snap came after that run, and replaying the
  saved points shows it fixing some of them.

**Known limits**
- Some misses are the model choosing the wrong thing, not aiming badly: on leader-line diagrams it
  often points at the written name instead of the part, and in code it can pick the wrong line.
  Zoom and snapping can't fix a wrong choice.
- Lines and curves on charts are still hard (the exponential curve was missed by 460 pt).
- Each point that needs a zoom costs about 2.5 s of model time. It runs alongside the reply and
  never delays a point, but it does slow the reply's generation a little while it runs.
- The benchmark screens are drawn, not real apps. Real PDFs and web pages may do better or worse.
- Not yet watched in the running app.

