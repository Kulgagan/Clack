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

*2026-11-24, committed as `f28d978`*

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

*2026-11-25, committed as `f28d978`*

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

*2026-11-25, committed as `f28d978`*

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


---

## 5. Quick 2D diagrams instead of 3D models

*2026-11-25, committed as `1d14fe4`*

**Problem.** Explaining something with a 3D model took a separate generation of up to 3,500 tokens
of JSON on the 9B: a median of **122 s** per model (57 s to over 500 s), with 1 failure in 15
(`bench/results/scenes/20261123-1949`), and the models often didn't look good.

**What changed**
- **The diagram is part of the reply.** The talk model writes one compact tag inside its normal
  answer, right after its first sentence:
  `[DIAGRAM:Water cycle; Evaporation -> Condensation: rises; Condensation -> Rain; Rain -> Evaporation]`.
  There is no second model call, no JSON, no validation and no repair. The tag is about 26 tokens
  (median), and speech starts before it is generated.
- **The model never writes coordinates.** `brain/clack_brain/diagram/layout.py` places everything
  in under a millisecond: a ring for cycles, a snake (rows of three) for long processes, layered
  rows or columns for everything else. Arrows bow around each other, and labels slide clear of
  other labels and boxes.
- **The parser is forgiving**, because a 9B makes small slips. It accepts `->`, `-->`, `=>`, `→`,
  `--` (plain line) and `<->`; `;` or `|`; chains like `A -> B -> C`; notes as `Name (note)` or
  `Name: note`; steps written as a list, joined in order; and a repeated arrow, which keeps both
  labels ("SYN / ACK"). The tag parser also accepts `[DIAGRAM; ...]` (a semicolon for the colon),
  which would otherwise have been read aloud.
- **The cursor walks the diagram exactly.** `[FOCUS:box]` highlights a box in your cursor color,
  steps the rest back, and flies the cursor to it as that sentence starts. The panel knows where it
  drew each box, so no screenshot or grounding is involved. A `[FOCUS]` that stands in for a word
  still says it ("then it falls as Rain").
- **Click a box to ask about it**, the way 3D parts worked. While a diagram is open, follow-up
  questions see its boxes and can focus them.
- **The panel** (`diagram.html` + `DiagramPanel.swift`) uses Home's look: paper, ink, the dotted
  ground, a serif title, glass boxes. Boxes draw in one after another and arrows trace in (about
  0.5 s, skipped under Reduce Motion). Hovering a box shows a pointer and a slight lift. It opens
  at the top right, sized to the diagram.
- **The prompt** has its own "Explaining things that are not on screen" section with one complete
  worked example. Without the example the 9B drew a diagram for 1 question in 8. It also now says
  many questions aren't about the screen, and never to `[POINT]` at things that aren't in it.
- **3D is still there**, behind a new Home toggle, "3D models instead of diagrams" (setting
  `visuals.models_3d`, off by default). Nothing was deleted.

**Files**
- `brain/clack_brain/diagram/` (new): `spec.py` (parser), `layout.py`, `manager.py`.
- `brain/clack_brain/protocol.py`, `protocol/gen_fixtures.py`, `protocol/fixtures/diagram.*.json`:
  `diagram.show` and `diagram.focus`.
- `brain/clack_brain/turn.py`: the `[DIAGRAM]` and `[FOCUS]` tags, box clicks, the open-diagram
  line. `brain/clack_brain/server.py`: `brain.diagrams`, closing, the setting resets the chat.
- `brain/clack_brain/parse/tags.py`: the new tags, longer tags, `;` / `|` after a tag name, FOCUS
  labels spoken, "as" as a cautious slot word.
- `brain/clack_brain/prompt/system_prompt.md`, `prompt/builder.py`: the diagram section (or the 3D
  one), and "many questions aren't about the screen".
- `brain/clack_brain/settings.py`, `home/home.html`, `config/settings.example.toml`: `visuals.models_3d`.
- `shell/Clack/Resources/web/diagram.html`, `shell/Clack/Overlay/DiagramPanel.swift` (new);
  `shell/Clack/Overlay/OverlayManager.swift`, `shell/Clack/App/TurnController.swift`,
  `shell/Clack/Core/Messages.swift`.
- `brain/tests/test_diagram.py` (new, 17 tests, including the real reply loop with a fake model).
- `bench/diagram_speed.py`, `bench/render_diagrams.swift` (new), results in `bench/results/diagrams/`.

**Checked:** 254 brain tests and 26 Swift tests pass; the shell builds. On the real 9B
(`bench/results/diagrams/20261125-0146`, 8 explain questions and 2 controls, unrelated screen):

| | 3D model (before) | 2D diagram (now) |
|---|---|---|
| Ready | median 122 s | median **5.1 s** after the reply starts (worst 9.3 s) |
| Extra model calls | 1 to 2 long generations | none |
| Model output | up to 3,500 tokens | median 26 tokens |
| Drawn when asked to explain | (always attempted) | 6 of 8; 0 of 2 control questions |
| Pointing at its parts | FOCUS3D | 22 of 22 `[FOCUS]` after a diagram found their box |

The first sentence is still ready in about 1 s. Renders of the real diagrams are in
`bench/results/diagrams/20261125-0146/contact_sheet.png`.

**Known limits**
- 2 of 8 explain questions still got no diagram (one was a markdown list instead). The 9B varies.
- Diagrams are often small (median 4 boxes, some only 2). That's simple, as asked, but sometimes thin.
- The model still sometimes opens with "that's not on your screen" before answering.
- Diagrams aren't saved for Home > History the way 3D models were; they're fast to redraw.
- The panel, the cursor flying to boxes and click-to-ask have only been checked in offscreen
  renders and tests, not yet in the running app.

---

## 6. Speech that flows, and captions that keep up

*2026-11-25, committed as `8dde9b1`*

**Problems**
1. Long sentences were cut off in the caption with "...".
2. The voice paused where it shouldn't, like a misplaced comma or full stop in mid-sentence.
3. The caption was a plain black box.

**Causes, measured**
- **Dead air between chunks.** Every chunk Kokoro synthesizes carries about 0.3 s of silence before
  the voice and 0.5 s after it, so chunks played back to back had 0.76 to 0.86 s of silence between
  them: twice a natural pause between sentences, and five times a comma's.
- **Cuts in mid-clause.** The chunker cut the first chunk at 12 words and later ones at 30 words
  even with no punctuation there ("...where water moves around our" / "planet"). Each chunk is
  synthesized as a finished sentence, so the voice dropped and paused as if at a full stop.
  4 of 169 chunks in 30 real replies were cut like that.
- **Captions** were a native two-line label with tail truncation, so the rest of a long sentence
  never showed.

**What changed**
- **Shaped edges** (`tts/edges.py`): each chunk's silence is cut back to a pause that fits how it
  ends: 0.26 s after `. ! ?`, 0.14 s after `, ; :`, 0.05 s where a long sentence had to be cut, with
  short fades. The first sentence also starts about 0.27 s sooner.
- **Cuts follow the text's own pauses** (`tts/chunker.py`). The first chunk still breaks at early
  punctuation, for fast first audio. Otherwise chunks are whole sentences; one past 30 words breaks at
  its last comma, else just before its last joining word ("and", "which", "because"...), and only a
  run with no break at all is cut at a hard cap (24 words for the first chunk, 48 after).
- **Word timings:** Kokoro predicts when every word starts, but `model.generate` threw that away. The
  brain now calls Kokoro's pipeline directly (`KokoroTTS.synthesize_timed`), maps the timings onto the
  caption's words and sends them with `speech.sentence_start` (`word_ms`, `duration_ms`).
- **Captions page instead of truncating** (`ClackCore/CaptionPager.swift`): up to two lines a page,
  broken after punctuation where possible, and each page turns when the voice reaches its first word.
  Without a voice they pace themselves.
- **A new caption** (`Overlay/CaptionView.swift`): frosted glass that blurs whatever is behind it,
  paper-tinted in light mode and dark in dark mode; Clack's serif voice (New York, 20 pt, about 60
  characters a line); words brighten as they're said; a small dot in your cursor color breathes while
  Clack speaks; a hairline edge and a soft shadow; it sits above the Dock. Pages rise in. Under Reduce
  Motion pages swap without moving, the dot holds still and every word shows at full strength.

**Files**
- `brain/clack_brain/tts/edges.py` (new), `tts/chunker.py`, `tts/kokoro.py`, `tts/player.py`.
- `brain/clack_brain/protocol.py`, `turn.py`, `protocol/gen_fixtures.py` and the
  `speech.sentence_start` fixture: the timings.
- `shell/Clack/Core/CaptionPager.swift`, `shell/Clack/Overlay/CaptionView.swift` (new);
  `Overlay/OverlayPanel.swift` (the old black caption is gone), `Overlay/OverlayManager.swift`,
  `App/TurnController.swift`, `Core/Messages.swift`.
- `brain/tests/test_tts_edges.py` (new, 6 tests), `brain/tests/test_chunker.py` (updated),
  `shell/ClackTests/CoreTests.swift` (6 caption paging tests).

**Checked:** 261 brain tests and 32 Swift tests pass; the shell builds.
- On the real Kokoro model, the water-cycle reply from the diagram benchmark: the silence between
  sentences went from 760 to 855 ms down to 310 ms each, and the reply from 24.9 s to 20.9 s, all of
  it dead air. Listen: `bench/results/tts_flow/before.wav` and `after.wav`.
- On the same 30 replies as above, the new chunker makes no mid-clause cuts (it was 4); every cut is a
  sentence end or a comma.
- The caption was checked in offscreen renders (paging, words lighting, light and dark), compiled from
  the real view code. An offscreen render can't show the blur of the real desktop.

**Known limits**
- The first chunk can still break at an early comma ("That's a great question,"), on purpose for
  fast first audio. The pause there is now comma-length, but its pitch may still fall a little.
- Word timings come from Kokoro's own predictions, so a caption word can lead or trail the voice by
  a few tens of milliseconds.
- Not yet watched and heard in the running app.

---

## 7. Process maps for bigger explanations

*2026-11-25, committed as `9947a03`*

**Problem.** Diagrams were simple flowcharts (a chain, a ring, layered boxes with arrows). That works
for most explanations, but not for bigger processes with several people or parts, decisions or loops.

**What changed**
- **A second kind of diagram, the process map** (a swimlane or cross-functional flowchart). Lanes are
  rows for who or what does each step, the flow runs left to right, and the shapes come from the
  standard flowchart set: rounded steps, start and end pills, decision diamonds with labelled
  branches, and data cylinders. Connectors are right angles with rounded corners.
- **The model spends no extra words on it.** The shapes are worked out from the text: a step ending
  in "?" is a decision, one ending in "database", "cache", "queue" and so on is data, a first or last
  step is a start or end. "Lane: step, step" puts steps in a lane.
- **One tag does both.** The 9B kept writing map syntax inside `[DIAGRAM]` tags, so any `[DIAGRAM]`
  with lanes, a decision or more than 8 steps is drawn as a map. `[MAP]` also works.
- **Layout built to stay readable** (`diagram/map_layout.py`, about 1 ms):
  - Columns advance only within a lane; a hand-off to the neighbouring lane drops straight down in the
    same column, which keeps maps from getting very wide.
  - Loops run along the empty bottom of their lane and up the gap between columns, never through a step.
  - Connectors sharing a gap get their own tracks.
  - A decision's right-hand corner goes to its most level target, and other branches step out of the
    bottom or top corner.
  - Labels sit on a connector's first leg, clear of steps and other labels.
- **A forgiving parser for what the 9B actually writes:**
  - steps listed in a lane are joined in order when nothing connects them, and with no arrows at all
    every step follows the one written before it;
  - a loose step follows the statement before it;
  - "Send the request" and "Send request" are the same step (filler words are ignored, typos match
    at 93%);
  - `A -> B, C -> D` means B then C, and `<-` is a backwards arrow.
- **No more pause before the diagram.** The model used to say one short sentence and then spend 3–5 s
  writing the tag, so the voice waited. The prompt now says "Here's a quick diagram." before the tag,
  and the diagram belongs to that sentence, so it appears as it is said.
- **No diagrams for quick answers.** A fact, a number, a name or a definition gets a plain answer.
- `[FOCUS]` also finds a box by its note ("Assess severity" for "Triage (assess severity)").
- The panel draws lanes as alternating bands with their names in a column on the left, and gets
  more room for maps (up to 1040 × 680 before shrinking).

**Files**
- `brain/clack_brain/diagram/map_layout.py` (new); `diagram/spec.py` (`parse_map`, `wants_map`, list
  steps, backwards arrows); `diagram/layout.py` (shapes, lanes); `diagram/manager.py`.
- `brain/clack_brain/protocol.py` (box shape, lanes, header); `parse/tags.py` (`[MAP]`, longer tags);
  `turn.py` (the diagram goes with the sentence that announces it); `prompt/builder.py`.
- `protocol/gen_fixtures.py`, `protocol/fixtures/diagram.show.map.json` (a real map, decoded on both sides).
- `shell/Clack/Resources/web/diagram.html` (lanes, shapes), `Overlay/DiagramPanel.swift` (map size,
  the cursor tip per shape), `Core/Messages.swift`.
- `brain/tests/test_diagram.py` (12 new tests, among them: on five maps, no connector crosses a step,
  every connector is right-angled, steps stay in their lanes, and no two branches share a corner).
- `bench/diagram_speed.py` (`--set maps`, `--set controls`, speech-stall estimate), `bench/render_diagrams.swift`.

**Checked:** 271 brain tests and 32 Swift tests pass; the shell builds. On the real 9B:

| | Result |
|---|---|
| Complex questions drawn as a process map | 3 to 4 of 6 across runs; the rest as simple step chains |
| Simple questions that stayed a simple diagram | 3 of 3 |
| Explain questions that drew any diagram | 8 of 8 (was 6 of 8) |
| Quick answers that drew one (controls) | 0 of 3, and 1 of 8 on a larger set (it showed how to work out a percent) |
| `[FOCUS]` that found its box | 63 of 64 |
| Map ready after the reply starts | median 7.6 s; tag about 70 tokens; layout under 2 ms |
| Longest speech stall (modelled) | 0.6 s (was 3.1 s before the lead-in change) |

Renders of the maps the model drew: `bench/results/diagrams/20261125-0457/maps_sheet.png`.

**Known limits**
- The 9B decides between a map and a simple chart, and sometimes picks the simple one for a process
  with real decisions.
- It sometimes writes muddled maps (people as step names with notes, two unconnected pieces). They are
  drawn as written.
- Busy maps can still have connectors crossing each other (never crossing a step).
- Not yet seen in the running app.

---

## 8. A Liquid Glass dictation bubble

*2026-11-25, committed as `0060447`*

**Problem.** The bubble by the cursor during dictation ("Listening...", the live words,
"Transcribing...") was an 80% black box, and a long transcript was cut to one line.

**What changed**
- **Real Liquid Glass.** The bubble uses macOS 26's own `NSGlassEffectView`, the system material that
  refracts what is behind it. The build machine only has the macOS 15 SDK, so the class is created by
  name at run time (its public settings: content view, corner radius, style). On older macOS it falls
  back to a frosted HUD material (`Overlay/LiquidGlass.swift`).
- **The lens look.** None of the public styles are see-through (regular is near-white over light
  content; clear is still frosted), so the bubble uses an undocumented glass variant that bends and
  mirrors what is behind it like a lens. It is guarded: if the setting ever disappears, the bubble
  falls back to the public clear glass.
- **Not too transparent.** On its own the lens was too clear: the warped content behind fought with the
  words. The bubble now keeps a clear rim, about 8 pt, that does the bending, and frosts the middle at
  85%, feathered into the rim. Over busy code the words read cleanly while the edges still warp it.
  With the frost, the text follows the system's light or dark mode, so it always matches the frost
  under it.
- **Shape and motion.** A capsule for one line, a rounded card when the words wrap. It glides to each
  new size as live words arrive, without blocking the main thread, and fades in and out. Under
  Reduce Motion it changes instantly.
- **The live transcript wraps to three lines.** It used to be cut to one, because any truncation mode
  forces a text field onto a single line. The bubble now keeps the newest words and drops the oldest
  behind a leading "…".
- Still click-through and hidden from screen capture, so it never shows up in Clack's own screenshots.

**Files:** `shell/Clack/Overlay/LiquidGlass.swift` (new: `LiquidGlassView`, `GlassContent`),
`shell/Clack/Overlay/Panels.swift` (`BubblePanel`).

**Checked:** the shell builds and 32 Swift tests pass. The real bubble class was shown on screen and
captured over a dark code editor and a light diagram: one-line capsules and a three-line transcript,
then the style options side by side (regular, clear, lens variants, washes, frost at 70 and 90%) to
choose the final mix.

**Known limits**
- The lens look relies on an undocumented glass setting found on macOS 26.6. A future macOS could
  change or remove it; the bubble then falls back to the public clear glass (more frosted, still glass).
- In dark mode it is a smoky glass even over light content. It follows the system, so the words always
  read.
- Not yet watched during real dictation.

---

## 9. Liquid Glass captions

*2026-11-25, not committed yet*

**What changed.** Clack's spoken captions now use the same Liquid Glass as the dictation bubble
(`LiquidGlassView`). A clear rim, 10 pt wide on the larger caption, bends and mirrors what is behind
it, and the middle is frosted at 85% so the serif words read over anything. Everything else stays as
in entry 6: pages that turn with the voice, words that brighten as they're said, the breathing dot in
your cursor color, a place above the Dock, and Reduce Motion.

- The old frosted panel's hand-drawn tint, hairline rim and drop shadow are gone; the system glass
  draws its own edge and depth. They're kept only for the frosted fallback on macOS before 26.
- The dot is now a small view inside the glass, so it always sits above the frost.
- Words not yet spoken are a little stronger (52% in dark mode, 42% in light, from 42% and 34%), so
  they stay readable on the frost over light content while still clearly waiting.

**Files:** `shell/Clack/Overlay/CaptionView.swift`.

**Checked:** the shell builds and 32 Swift tests pass. The real caption view was shown on screen
mid-sentence (some words said, some waiting) and captured over a dark code editor and a light diagram:
the rim refracts the code and the diagram's lines, and the words stay legible on both.

**Known limits:** the same as entry 8 (it relies on the undocumented lens variant, with a fallback
to the public clear glass). Not yet watched during real speech.

---

## 10. The glass edge and the frost melt together

*2026-11-25, not committed yet*

**Problem.** On the dictation bubble and the captions, the clear lens rim and the grey frost in the
middle read as two separate things: a glass frame around a grey card. The frost was a rounded rectangle
set 8 to 10 pt inside the glass, with only about 9 pt of softening, so its edge was a visible line.

**What changed.** The frost now fades in from the edge instead of starting at an inset. It begins 1 pt
from the outer edge at zero strength and rises on an eased curve (smoothstep) to full strength 10 pt in
on the bubble and 15 pt in on the larger caption. A first version faded in over 17 and 26 pt, which
blended well but left the clear border too thick. The mask is drawn as half-point rings stepping
inward, smooth with no banding, and every ring keeps the glass's own corner radius (capped so a
one-line pill stays a pill). The fully frosted middle is therefore a rounded card, and the fade spreads
a little wider round each corner. A first version shrank each ring's radius by its inset, which left
the full-strength grey with square inside corners. The outer few points stay nearly clear, so the warp still shows there, and the refraction
dissolves into the frost with no boundary. The grey and its strength (85%) are unchanged, so the text
stays white.

**Files:** `shell/Clack/Overlay/LiquidGlass.swift` (`featheredMask`, `frostStrength` / `rim` / `feather`),
`shell/Clack/Overlay/CaptionView.swift`, `shell/Clack/Overlay/Panels.swift` (`BubblePanel`).

**Checked:** the shell builds and 32 Swift tests pass. The real caption and bubble were captured before
and after over a dark code editor and a light diagram, and the corners compared at full resolution: the
frost's edge line is gone, the fade is smooth, and the inside corners of the grey are rounded on the
caption, the wrapped bubble and the one-line pills.

---

## 11. Speed audit: faster replies, starts and dictation, with the same output

*2026-11-25, not committed yet*

**Measured first.** Your own turn metrics (`metrics/turns.jsonl`) and `brain.log` showed where time went:
the screenshot prefill (about 5.5 s) gated the first token on most turns; the system prompt took 10 to
15 s to prefill at every launch and again after every 10-minute idle reset; dictation cleanup took 450
to 730 ms (up to 5.7 s); and a barge-in while Clack was speaking cost exactly 3 s.

**What changed**
- **Pipelined decoding** (`llm/mlx_engine.py`, `_step_ahead`). Each step queues the next token's forward
  pass on the GPU (`mx.async_eval`) before waiting for the current token, so the GPU no longer idles while
  Python hands the token out and builds the next graph. Greedy output is byte-identical with and without
  the presence penalty. 9B: 17.1 → 18.6 tok/s. 2B: 62 → 73 tok/s. First token is slightly sooner too.
  Grounding and zoom use the same loop.
- **Kept prompt start** (`MLXEngine.open_conversation`, `builder.stable_prefix`). A new conversation starts
  from a copy of the previous one's L1 cache when L1 is unchanged, or from the part of the system prompt
  before your memory when only the memory changed. That part (no user data) is also written to
  `cache/prefix-<id>.safetensors`, checked against the model files, MLX versions and exact tokens.
  Opening a conversation: 9.7 s → 0.02 s (idle reset, new chat), 0.36 s (memory changed), 0.46 s
  (relaunch). Brain start to ready: 19.9 s → 11.4 s. Replies were identical to the old path.
- **No talk-mode partial transcriptions** (`turn.py`, `stt/parakeet.py`). The shell only shows partials
  while dictating, but talk turns re-transcribed the audio every 2 s on the GPU, slowing the screenshot
  prefill running at the same time. Dictation keeps its partials. Talk turns over 25 s still commit
  segments in the background, so their release is as fast as before.
- **The screen line is read with the screenshot** (`MLXEngine.prefill_ahead`). The `[screen]` line is known
  as soon as the screenshot is in, so it is prefilled then, while you talk. Tokens that could merge with
  what follows are left out, and a stroke crop (which goes first) makes the token diff roll back as usual.
  Time to first token with a warm image: 450 → 240 ms. The split moves logits by bf16 rounding only (max
  0.28, KL 3.5e-3, the same as splitting the prefill anywhere else), so greedy text can differ in a word
  or a coordinate unit, as it already could with staged prefill.
- **Barge-in fix** (`turn.py`). A cancelled speech pipeline never reported done, so interrupting a reply
  after its text was written held the new turn for the full 3 s wait in `interrupt()`, and committed the
  interrupted turn's history up to 300 s later, possibly in the middle of a later turn. `interrupt()` now
  wakes the reply and cancels its grounding and zoom work. New test: 3.0 s → under 0.5 s.
- **Late zooms stop when they can't be used** (`turn.py`). A zoom racing a sentence that already started
  is cancelled once the next sentence starts. Its point would be thrown away anyway, and it kept the GPU
  busy at talk priority. A cancelled grounding no longer raises inside the reply loop.
- **Cleanup prompt warmed while you dictate** (`dictation/flow.py`, `MLXEngine.prewarm`). The cleanup
  prompt names the app, so dictating into a different app re-prefilled it on release. It is now prefilled
  for the focused app when recording starts. Cleanup: 488 → 335 ms per dictation into a new app.
- **Faster model image** (`vision/images.py`, `resize_lanczos`). The Lanczos downscale runs in 4 horizontal
  bands on threads. Each band reads its own source rows through `box`, so the image is pixel-for-pixel the
  same (tested on noise at five screen sizes). 44 → 13 ms per turn.
- **No Hub requests for cached speech models** (`hub.offline`, `runtime._load_cached`). Parakeet and Kokoro
  asked huggingface.co about their cached files on every launch (4 requests). They now load offline,
  falling back to the old path if a file is missing.
- **Smaller things.** The image processor is warmed at load (its first call took 186 ms on the first
  screenshot). The shell starts the screenshot before the turn's Accessibility reads, and still sends it
  after turn.begin. The window-title read has a 0.5 s messaging timeout instead of the 6 s default, so a
  hung app can't freeze the turn start. Turn metrics gain `t_tts0_asked` / `t_tts0_done`.

**Files**
- `brain/clack_brain/llm/mlx_engine.py`, `llm/engine.py`, `llm/openai_compat.py` (signature only),
  `turn.py`, `stt/parakeet.py`, `dictation/flow.py`, `vision/images.py`, `hub.py`, `runtime.py`,
  `server.py`, `prompt/builder.py`, `tts/player.py`.
- `shell/Clack/App/TurnController.swift`, `shell/Clack/AX/AXHelpers.swift`.
- Tests: `brain/tests/test_interrupt.py` (new), `test_stt_session.py` (new), `test_pointing.py` (2 new),
  `test_vision.py` (1 new).
- `README.md`: startup time, the two optimizations, the cache file in "Data on disk".

**Checked:** 279 brain tests and 32 Swift tests pass; the shell builds in debug and release with no
warnings. On the real models:
- `bench/diagram_pointing_eval.py --stages ground,zoom640@384` gave all 40 grounded and all 40 zoomed
  points identical to unmodified HEAD (`diagram_pointing_at-f98ad72_*` vs `diagram_pointing_20261125-0634`).
  Grounding median 1.10 → 1.04 s, zoom 2.48 → 2.37 s.
- `bench/fake_shell.py`, the same 6 spoken questions against both versions: median release to first audio
  3.48 → 2.75 s. Prompt tokens left on release went from 51–99 to 19–30.

**Found, not changed**
- **Pointing accuracy dropped with the diagram and process-map prompt.** The same benchmark at `f28d978`
  gives 20% ground / 50% zoom hits (`diagram_pointing_at-f28d978_*`, matching the 01:24 run). At HEAD it
  gives 12% / 40%, with median zoom error 2 → 10 pt.
- **Grounding often times out in real use**: `brain.log` has repeated "grounding failed ... TimeoutError"
  (6 s), when it competes with the reply's decoding, zooms and speech. Pipelined decoding helps, but the
  scheduling (grounding ties with decoding at talk priority) is unchanged.
- **Cleanup's 1.2 s timeout doesn't cover its system-prompt prefill**, which is how cleanups took up to
  5.7 s. The warm-up removes the usual cause; the timeout itself is unchanged, so no transcript is
  inserted raw that wasn't before.
- **The first sentence to its audio** takes about 640 ms in your metrics against about 100 ms + 14 ms per
  word for Kokoro alone. The new `t_tts0_*` metrics will show whether the rest is waiting for the GPU.
- **Swap.** Model weights aren't wired (`mx.set_wired_limit`), so macOS can page them out under pressure.
  That would explain the slow outliers after long sessions. Wiring them would keep Clack fast at the cost
  of other apps, so it's your call.

---

## 12. Cleanup: dead code out, one module per job, same behaviour

*2026-11-25, not committed yet*

**Goal.** Make the code smaller and easier to change one feature at a time, with nothing the app does
changing.

**Split into their own modules**
- **Pointing** (`brain/clack_brain/pointing.py`, new). Grounding, snapping, the zoom race and late
  refinement moved out of `turn.py` into one `Pointing` class. `turn.py` now just hands it each visual tag.
- **Zoom re-ask** (`vision/zoom.py`, new). Talk turns and agent clicks had two copies of "ask on a close-up,
  read the point back, keep it only if it stayed near". Now one `zoomed_point`.
- **Kept prompt start on disk** (`llm/prompt_cache.py`, new). The save / load / signature code for
  `cache/prefix-*.safetensors` moved out of `mlx_engine.py`. The engine also shares one cache-copy helper
  between `fork` and kept prefixes, and one side-cache helper between `complete`, `prewarm` and `chat_tools`.
- **3D scene files** now belong to `scene3d/manager.py` instead of the memory store.
- **Swift panels.** `Overlay/Panels.swift` held six unrelated windows; each is now its own file
  (`CardPanel`, `Scene3DPanel`, `TextBoxPanel`, `BubblePanel`, `PromptPanel`, `JobPanel`), on a shared
  `NonActivatingPanel` base. The 3D and diagram panels share a `WebPanel` base (page loading, the "ready"
  queue, messages). `Displays` moved out of `ScreenCapture.swift` into `Capture/Displays.swift`.
- **Shared helpers instead of copies.** `TurnOrchestrator.busy` (was written out three times),
  `WebAssets.jsString` (three copies), `Displays.primaryHeight` (six copies), `Displays.forTurn`, one HUD
  background for the panels, one factory for the four drive-mode agent tools, one cycle finder for both
  diagram layouts, one box-name and arrow-chain parser for `[DIAGRAM]` and `[MAP]`, and one size validator
  type for 3D shapes (ten copies).

**Removed because nothing used them**
- Files: `brain/clack_brain/home.py` (a fallback for a missing `home_api.py`), `vision/strokes.py` (a
  Python copy of the Swift stroke classifier that only its own tests called; its circle check moved into
  the Swift tests), `config/settings.example.toml` (stale copy of `settings.DEFAULTS`), the
  `dictation.inserted` fixture, and the ignored `brain/sidekick_brain/` leftovers.
- Messages and paths: `dictation.inserted` (the brain stored it and never read it), the `box` and
  `badge` drawings and the `set_value` / `move` drive actions (nothing ever sent them), `GET /api/scenes/<id>`
  and `/health` (no caller).
- Code: unused functions, constants, fields and settings keys in both halves, e.g. `l3_parts`,
  `encode_jpeg`, `from_jpeg`, `run_sync`, the STT protocols, `disable_thinking` / `vision` in
  `models.toml`, `on_turn_done`, `last_metrics`, the never-registered model listeners, and in Swift
  `helloSent`, `errorAction`, `splitOnPauses`, `isHolding`, the unused AppKit conversions in `DisplayMap`
  and the unused `JSONValue` accessors.

**Checked**
- 272 brain tests pass (279 before: the 6 tests of removed code and one fixture are gone) and 30 Swift
  tests (32 before: two tested removed `DisplayMap` conversions). The shell builds in debug and release
  with no warnings. vulture and ruff find no unused code left (apart from fields that are written to
  JSON and callback parameters the frameworks require).
- Old against new, on an untouched copy of the previous commit:
  - The MLX engine on the real 2B model, greedy: open with kept prefixes, image prefill, prefill-ahead,
    fork (point and box), rollback, history, a relaunch that loads the prompt cache from disk, complete,
    prewarm and tool calls. Every output and token count is identical, and the cache files are byte-identical.
  - 153 real replies (bench runs and your conversation logs): every tag event and all 79 diagrams and
    process maps identical.
  - 943 3D scenes (23 real ones and mutations): identical results and identical repair error text.
  - Agent tools: identical schemas, order, tiers and permission text.
  - The brain over its WebSocket and Home API with `--no-models`: identical replies, except that a
    `dictation.inserted` frame is now refused, as it is no longer part of the protocol.

**Found, not changed**
- Swift Testing needs explicit framework paths since the Command Line Tools update installed during this
  session (`swift test` says "no such module 'Testing'", the unchanged code too):
  `swift test -Xswiftc -F -Xswiftc /Library/Developer/CommandLineTools/Library/Developer/Frameworks -Xlinker -F -Xlinker /Library/Developer/CommandLineTools/Library/Developer/Frameworks -Xlinker -rpath -Xlinker /Library/Developer/CommandLineTools/Library/Developer/Frameworks -Xlinker -rpath -Xlinker /Library/Developer/CommandLineTools/Library/Developer/usr/lib`
- `test_ensure_reports_bytes_as_they_land` (hub download progress) failed twice in about 40 full runs
  under load; it depends on thread timing. Both versions passed it 20 out of 20 times when run alone.
- Kept: `bench/results/` (the measurements the reports cite) and the logo animations in `assets/`
  (brand files, not used by the app).

---

## 13. The first reply after a start now has sound

*2026-11-25, not committed yet*

**What was wrong.** On the first spoken reply after the brain started, the audio watchdog decided the
speakers were not responding: the reply showed captions only, with no sound, and later replies played
normally. It happened about two starts in three, before and after entry 12.

**Why.** The speakers were only opened when the first sentence was ready to play. The watchdog measures
"time since the speakers last called back", and before that moment nothing existed to call back, so its
clock had been running since the reply started, about 2 s earlier. Opening the speakers then blocked for
0.2 to 0.3 s, so the watchdog's next check ran right after the sentence was queued and before the
speakers' first callback (6 ms later): "audio queued, no callback for 2 s", a stall. When the open took
under a quarter second the check landed later and the reply played, which is why it was intermittent.
Later replies were fine because the speakers stay open once opened.

**What changed**
- **The stall clock only runs while audio is queued** (`tts/player.py`, `SpeechPipeline._watchdog`). A real
  stall (audio queued, no callbacks for 1.5 s) is still caught and still falls back to captions.
- **The speakers open as soon as the voice has loaded** (`runtime.py`, `ModelManager._open_audio`, new
  `AudioPlayer.open`), unless the voice is turned off. The first reply now plays like every later one, and
  the 0.2 to 0.3 s open happens during startup instead of before the first word. If they cannot open then,
  the first reply opens them as before. The output now stays open from startup instead of from the first
  reply until quit, as it already did after the first reply.

**Checked**
- New tests (`test_speech.py`): a speaker that only opens at the first sentence, slowly, with a first
  sentence that arrives after the stall limit. It failed before the change with the same "audio output
  stalled" warning and passes now. A speaker that stops calling back mid-reply is still caught.
  `test_startup.py` checks that the speakers open once the voice is loaded, stay closed with the voice off,
  and that a failed open does not stop loading. 276 brain tests pass.
- Real models, `bench/fake_shell.py` on three fresh brain starts (2 spoken turns each, all pointing): no
  stall on any first reply; the speakers opened in about 100 ms during loading. Before the change the same
  run stalled on the first reply in 2 of 3 starts (timing probes showed the sequence above).

**Found, not changed**
- The first reply of a session is still about a second slower to its first word than later ones (4.4 to
  5.0 s against 3.2 to 4.2 s here). It is not the speakers, which are already open by then; I have not
  measured where it goes (likely the session's first screenshot and grounding).

## 14. The buddy points while it explains

*2026-11-25, committed as 4718aec*

**What was wrong.** Pointing is the main feature, but when asked to explain something on screen the buddy
often just talked. In the conversation logs (2026-11-24/25) about half of the "explain this" turns had no
visual tag at all ("the first column of circles is the input..."), and "explain it with a diagram" drew a
new [DIAGRAM] instead of using the one on screen. The new bench reproduced it: 38% of explanations had no
point, the first point came in the third sentence, and "with a diagram" never pointed on screen.

**Why.** The prompt asked for only 2 to 5 parts and at most 6 tags, had no example of an on-screen
explanation (the diagram rule next to it has a long one), and its diagram rule ("when they ask how
something works ... answer with a quick diagram") also matched questions about things on screen. The 9B
also simply forgets tags, and nothing caught a sentence that named a visible part without one.

**What changed**
- **Prompt** (`prompt/system_prompt.md`, `prompt/builder.py`). Whenever a reply talks about something
  visible, it points at it. An explanation points from its first sentence, covers 3 to 7 parts with one
  point per sentence, points at unlabelled parts too (with a short name), starts from what the user
  circled, and uses the diagram on screen even when they say "diagram" (a new [DIAGRAM] only when they ask
  to draw or make one). A worked example (a heart diagram) shows the shape. "What's on my screen" points at
  each thing it names. The example's points are written as `{@x,y}` per mille and shown in the model's own
  coordinate format (`builder.example_xy`).
- **Cap** 6 -> 8 visual tags (`turn.MAX_VISUAL_TAGS`).
- **Auto-points** (`pointing.named_element`, `turn._generate`). In a reply about the screen (the user
  circled or pointed, the model already pointed, or the reply talks about the screen), a sentence that got
  no tag but names on-screen text (OCR lines and AX titles: "the positional encoding", "the compressor")
  points at that text, with no model call. It waits until the next sentence begins, so a tag written just
  after its sentence still wins. Skipped: replies that draw a diagram, labels on screen more than once
  (unless one is inside the user's stroke), single short or common words, long lines such as window
  titles, and the label the buddy is already on. Logged as `AUTO_POINT` tags and the `points_auto` metric.
- **Corner guard** (`pointing.corner_answer`). After the prompt change the 9B sometimes answered grounding
  on a code screen with a line and column, `[POINT:11,10]`, which would send the buddy to the top-left
  corner. A grounding answer in the corner while the reply pointed elsewhere now keeps the reply's guess
  (`points_ground_corner` metric). A real corner target (the Apple menu) still works.

**Checked**
- New bench `bench/explain_pointing_eval.py`: the questions from the logs (how does this work, explain it
  with a diagram, what is this right here with a circle, walk me through it, what's on my screen) on 7
  screens, including a neural network and a transformer like the ones in the logs, 2 samples each, A/B
  against a worktree of HEAD. `--rescore` replays saved replies through the real reply loop with OCR.

  | | Before | Prompt | Prompt + auto-points |
  |---|---|---|---|
  | Points per explanation | 2.8 | 5.0 | 5.7 |
  | Explanations with no point | 38% | 13% | 9% |
  | Sentences with a point | 28% | 52% | 59% |
  | First point (median sentence) | 2 | 1 | 0 |
  | "What's on my screen": no point | 71% | 14% | 7% |
  | "Explain it with a diagram": drew a new one | 100% | 79% | 79% |

  Controls unchanged: "what app am I in" gets at most one point, and how something works that is not on
  screen still gets a [DIAGRAM] and no [POINT].
- Auto-points: all 52 in the replay land on text their sentence names; 29 are on the part itself, the
  rest on its written name (a leader-line label, an axis label, the figure's title).
- Grounding accuracy (`diagram_pointing_eval.py --stages ground,zoom640@384`, greedy, 40 fixed parts):
  hits 12% -> 18% grounded and 40% -> 48% after zoom, but mean error 66 -> 80 pt, from the corner answers
  above (now guarded) and two chart lines. Any prompt edit moves this model's grounding; see entry 11.
- Timing (`--race --ocr`, same day): 20/24 points shown within 0.25 s of their sentence against 20/22
  before; worst 0.9 s against 3.4 s.
- 283 brain tests pass (7 new: label matching, auto-points through the real reply loop, a tag after its
  sentence not doubled, no auto-points off-screen, the corner guard, example coordinates per format).

**Found, not changed**
- "Explain it with a diagram" still draws a new diagram 79% of the time when one is on screen; the 9B
  follows the word "diagram" over the rule. It then walks its own diagram with [FOCUS], so the cursor
  still moves, just not on the screen.
- Point accuracy is still the weak part, not the number of points: about half land on the part after zoom
  on diagrams, and code lines are worst. Not yet tried on real screens with a person at the Mac.

## 15. The voice no longer crackles while the brain works

*2026-11-25, not committed yet*

**What was wrong.** While Clack spoke, the voice crackled and dropped out for moments, mostly while the
reply was still being written and the buddy was pointing.

**Why.** The speaker was fed from a Python callback (sounddevice) inside the brain process, asking for
20 ms of audio at a time with about 30 ms of device buffer. The callback needs the GIL, which it shares
with token decoding, Kokoro synthesizing the next sentence, grounding, zoom crops and the event loop.
A probe that played silence through the same stream while the real models did that work
(`audio_probe.py`, scratchpad) measured gaps between callbacks of up to 401 ms with decoding and
synthesis together, and 340 ms with grounding and zoom added, against 20 ms when idle. Every gap longer
than the buffer is a moment the speaker runs dry. PortAudio's underflow flag stayed at 0 throughout
(on CoreAudio a late callback holds up the IO thread instead), which is why nothing ever logged it.
The worst gaps came with the Mac at a load of 100+ and 2.7 GB of swap (Clack's models plus a second
copy of the 9B), which is the brain's real situation next to a browser and an editor. MLX is not the
holder: `mx.eval`, `.item()` and `np.asarray` all release the GIL while the GPU works (checked: another
thread waited at most 29 ms during a 2.4 s GPU wait). The audio itself is clean: no clipping (peaks 0.3
to 0.43), and the sharp sample jumps are ordinary fricatives.

**What changed**
- **The speaker runs in its own small process** (`tts/audio_out.py`), started by `AudioPlayer`
  (`tts/player.py`) as a plain subprocess with two pipes. Its callback shares a GIL only with a pipe
  reader and an event sender, and its few MB of memory stay resident. `AudioPlayer` keeps its interface
  (enqueue, clear, busy, callbacks, on_segment_start, on_drained, open, restart, close), so the speech
  pipeline, the stall watchdog and interrupts work as before. A segment counter and a generation number
  (bumped by every clear) make `busy` exact and keep a cleared sentence from ever being reported.
- The speaker process's threads ask macOS for user-interactive scheduling, and the device buffer is
  150 ms instead of about 30, so a busy Mac pausing it for a moment is not heard. "start" and "drained"
  are timed from CoreAudio's output clock so the buddy and captions stay in step with the voice.
- A late callback is now logged: `audio callback N ms late (dropout)` in brain.log.

**Checked**
- The probe next to a busy 9B (the same load that made the old player drop out), worst gap between
  callbacks per scenario (idle / synthesis / decoding / decoding + synthesis / all of that + grounding
  and zoom): old player 20, 98, 62, 166 and 369 ms in one run (25 to 38 ms in a luckier run); new player
  20 ms in four of five, and one 116 ms gap in the heaviest scenario. On a quiet Mac both stay at 20 ms.
  The device buffer was then raised from 80 to 150 ms to cover a gap like that one.
- With a bigger buffer the sentence-start event would come a buffer's length before the sentence is
  heard, putting the buddy and the captions ahead of the voice. The speaker process now times "start"
  and "drained" from CoreAudio's output clock (outputBufferDacTime), so they arrive when the audio is
  heard (checked: a 0.1 s segment then a 0.2 s one start 100 ms apart, drained 300 ms after the first).
  The first sound of a reply comes about 80 ms later than before.
- New tests in `test_speech.py` on the real output device (they play silence): segments start in order
  and drain, clear drops queued audio and its late events, and a killed speaker process stops the tick
  count (what the watchdog looks for) and a restart plays again. That last test caught a bug before it
  shipped: a restarted process started at generation 0 and silently dropped all audio.
- End to end with the real brain (`bench/fake_shell.py`, a scratch CLACK_HOME, 5 spoken turns with
  pointing, grounding and zoom): the speaker process starts with the voice, every reply played, and
  brain.log has no late-callback or stall warning.

**Found, not changed**
- Under synthetic CPU load alone (10 busy processes) the old player held up too; the dropouts need the
  brain's own threads to be busy or paging, which is why they came and went.
- The 116 ms gap shows the Mac itself can pause even a small process under that much load; 150 ms of
  buffer covers what was measured, not every possible stall. If it still crackles, brain.log will now
  say so with the gap length.


## 16. Pointing lands on the screen, not on a diagram of its own

*2026-11-25, not committed yet*

**What was wrong.** The buddy often pointed at the wrong thing, or not at the screen at all.

**Why (root causes, in the order they cost the most).**
- **It pointed at a diagram it drew instead of the screen.** In the logs (17:14 to 17:24) the user
  circled a neural network and asked "can you show me on, like, this neural network how it works?", and
  the reply drew a new [DIAGRAM] and walked its own boxes with [FOCUS]; its words described the real
  screen ("the input layer on the left, the pixel grid of the 9"). End to end, "walk me through this
  diagram" did the same on a heat pump diagram. The rule against it sat in the system prompt, and the
  diagram rule next to it ("how something works -> a quick diagram") won.
- **The reply's own coordinates are not looked up.** On the neural network the reply wrote (100,200),
  (300,300), (500,400), (700,500): a diagonal, not the screen. Every point rests on grounding, snapping
  and zoom.
- **Grounding inside the persona conversation is weaker** than the model can do: asked in Qwen's own box
  format in a fresh conversation holding only the screenshot, the median grounding error fell from 58 to
  22 pt (`bench/grounding_formats_eval.py`, 58 parts on 7 screens; inside the conversation the model
  answers "I can't output bounding boxes"). But after snapping and zoom every variant lands the same
  34/58 parts (box format inside the conversation with the answer started for it, a fresh conversation,
  and a box-format zoom: 27 to 34). So the question format is not what limits the final point.
- **What is left is the 9B's eyesight at a third of Retina resolution**: after the whole pipeline it
  misses code described in words (4 of 5), which of several identical columns is "the first hidden
  layer" (one column off, about 180 pt), and lines on charts; on diagrams with leader lines it lands
  on the part's printed name rather than the part.

**What changed**
- **A circled thing, or "this diagram" / "this network", is shown on screen** (`turn.py`). Unless the
  user asks for a drawing ("draw", "sketch", "a diagram", "an even more complex diagram"; not "this
  diagram"), a [DIAGRAM] in the reply is dropped, its [FOCUS] steps become [POINT]s at the same names on
  the screenshot (grounded by name, starting from the middle of the circle), and a bare "Here's a quick
  diagram." is not spoken. Metrics `diagrams_dropped`, `focus_to_point`.
- **The instruction sits next to the circle**: the "[user circled]" line now ends "When you talk about
  it or its parts, point at them in image 1." The system prompt's rule says the same as the code.
- **Auto-points (entry 14) also count a question that names on-screen text or says "this" / "here"** as
  being about the screen ("what does the expansion valve do?" now points at it).
- Tried and not adopted: Qwen's box format for grounding (in the conversation, with the answer started,
  or in a fresh conversation at about 3 s more GPU per turn) and for zoom. `GenParams.answer_prefix`
  (MLX) stays for the bench.

**Checked**
- End to end with the real brain on the heat pump diagram: "walk me through this diagram" now moves the
  buddy Compressor -> Condenser -> Expansion valve -> Evaporator -> Compressor, all five inside their
  boxes, where before it drew its own diagram. The 17:15 reply from the logs, replayed through the real
  reply loop, points at the three layers on screen and draws nothing.
- 291 brain tests pass (new: the dropped diagram and its focus steps, a diagram still drawn when asked for
  or when nothing on screen is meant, what counts as asking for one, questions that name on-screen text).

**Found, not changed**
- The remaining misses above need better eyes than the 9B at 1024 px: a dedicated grounding model, or
  sending the OCR lines to the model so it can pick code lines by their text. Real screens have not been
  measured: turn on Debug > "Capture eval sample" (or `debug.save_captures`) while using Clack, then
  `bench/make_pointing_set.py` and `bench/pointing_eval.py`.
- A circled turn waits 3 to 5 s from the end of speech to the first token (the circle's zoomed crop is a
  second image read after release); seen in the metrics, not looked into.

## 17. A circled question starts as fast as any other

*2026-11-25, not committed yet*

**What was wrong.** When the user circled something while talking, the reply started seconds late: in the
metrics, a median of 4.8 s from "transcript and screenshot ready" to the first token over 41 circled
turns, against 0.45 s over 19 turns without a circle.

**Why.** The circle's close-up (image 2) was cut and read only after release, in `_reply`, although the
shell sends the stroke 0.32 s after the mouse stops, usually while the user is still talking. Reading it
was expensive: up to 768 px, about 450 image tokens, 3.5 s or more on the 9B. And for a big circle (the
usual "this whole network") the close-up was barely sharper than image 1 (a 920 pt circle came out at
0.8 px per pt, against image 1's 0.68), so those seconds bought almost nothing.

**What changed**
- **The crop is read as soon as the stroke arrives** (`turn.on_stroke` -> `_read_stroke_crop`), right after
  the screenshot's own prefill, followed by the screen line (as for turns without a circle). A newer
  stroke replaces it (rollback to the screenshot mark, then the new crop); two strokes in a row read
  only the latest. At release `_reply` only waits for it, or reads a stroke that came with the release.
  An abandoned turn reads nothing. Metric `t_crop_done`.
- **The close-up is sent only when it adds detail** (`vision.images.circle_crop`): at least 1.5x sharper
  than image 1, and at most 512 px (about 250 tokens). A big circle gets its coordinates only, and the
  "[user circled]" line then leaves out "Image 2 is a zoomed view of it". Metric `stroke_crop`.

**Checked**
- `bench/fake_shell.py` has a new `--circle x1,y1,x2,y2` (sent `--circle-at` seconds into the question).
  Three circled questions on the neural network screen, real brain, before -> after:
  chord-up -> first token 6.1, 7.8, 8.6 s -> 1.1, 3.9, 1.8 s; ready -> first token 5.8, 4.0, 4.0 s ->
  0.78, 0.77, 0.76 s; chord-up -> first audio 9.0, 10.3, 9.6 s -> 2.8, 5.4, 3.5 s. Reading the crop early
  but at 768 px helped only the 12 s question (0.7 s) and not the shorter ones (6.0, 7.5 s): the read
  could not finish before release. The buddy still pointed at the layers on screen in all three.
- 295 brain tests pass (new: the crop is read while talking and not again at release, a second circle
  replaces the first, quick circles read only the latest, an abandoned turn reads none, the big and small
  circle sizes).

**Found, not changed**
- The second question's 3.9 s is the transcript: speech-to-text finished about 3 s after release in that
  turn, before and after this change alike (the turn began right after the previous reply's speech).
- The screenshot itself still takes about 5.2 s to read after chord down, so a question shorter than that
  waits for it (no circle needed).

## 18. The buddy wiggles and sparks when you let go

*2026-11-25, not committed yet*

**What was asked.** The moment the talk or dictation keys are let go, the buddy should shake a little,
playfully, with small sparks coming out of it in the user's buddy color.

**What changed**
- **`BuddyCursorView.celebrate()`**: the arrow swings about its tip like a damped spring (about 16
  degrees, two or three swings, 0.55 s) with a quick springy pop in size (1.16 -> 1), and a burst of about
  20 sparks (soft dots in buddy.color, a few four-point twinkles slightly paler) flies out, arcs down a
  little and fades within about half a second. The swing is a rotation, not a sideways shake: macOS
  shakes sideways to say "wrong" (a rejected password). The arrow and everything drawn on it (glow,
  spinner, dots) sit in one container anchored at the tip, so the tip keeps pointing where it was. A
  second release mid-way restarts it; nothing waits for it. Reduce Motion: nothing moves, the sparks
  appear around the arrow and fade in place. The spark colors follow buddy.color changes (paint).
- **The curve lives in ClackCore** (`ReleaseWiggle`), sampled into keyframes, and is unit tested (starts
  and ends at rest, peak 8 to 16 degrees, 3 to 7 zero crossings, under a quarter of the peak in its
  last third).
- **`TurnController.endTurn`** plays it for `released` (talk, dictation, stopping hands-free), not for a
  cancelled chord. It runs in the shell at the release, before anything is heard back from the brain.

**Checked**
- Frames rendered offscreen with CARenderer at 60 Hz, on the Home beige and on a dark background, in the
  owner's color (#22D3A6): the pop at 30 ms, the swing at 80 to 180 ms, sparks spreading at 180 to 380 ms,
  at rest by 600 ms. The first twinkle tint (the glow's 43% tint) all but vanished on beige; they now use
  the 22% tint. The burst stays inside the buddy panel's 48 pt margin.
- `swift build` clean, 34 Swift tests pass, `build/Clack.app` rebuilt and signed.

## 19. No note cards in spoken replies

*2026-11-25, not committed yet*

**What was wrong.** Now and then a plain spoken reply also opened a block of text at the top right: a
[CARD] note card that repeated what Clack had just said ("What I do: I help you with your Mac app...").
The captions already show the words, so it was redundant. In the logs, 4 of 61 talk replies had one.

**Why.** The system prompt offered `[CARD:title|body]` "for shortcuts, formulas, or anything easier to
read than to hear", and with nothing pointed at, the card opened in the top right corner.

**What changed**
- The prompt no longer offers [CARD]. In a talk reply, a [CARD] the model writes anyway (earlier turns
  in the history have them) is dropped: not shown, not spoken (metric `cards_dropped`). The only panel a
  reply opens is a diagram. Agent results and the 3D model notice (both off by default) still use cards,
  and History can still replay the cards of older turns.
- Removed what only talk cards used: `Turn.card_ids`, the `cards` / `card_ids` fields of new turn logs
  (Home reads `t.cards || []`) and `Brain.cards`.

**Checked**
- The 19:22 reply from the logs, replayed through the real reply loop: no card, and the spoken words are
  exactly the reply without it. The prompt test checks [CARD] is gone and [DIAGRAM] is still there.
  297 brain tests pass.

## 20. The audit's bugs: Esc while thinking, quick re-presses, loading, and the rest

*2026-11-27, not committed yet*

**What was asked.** Fix every bug in `audit.md` (the read-only audit of 2026-11-25 at `5f898c2`). Its
speed table (D1, D4 to D11) and its code-simplification list were left alone; D2 and D3 are bugs 4 and 5.

**What changed**
- **1. Esc, or the talk keys again, while the spinner shows now stops the reply.** Before the reply starts
  nothing is "replying", so `interrupt()` did nothing and the turn was answered anyway, over the new
  question, and could leave the new question without its screenshot. Now `interrupt()` drops a turn that
  was let go but has not started replying (`_abandon`), and `_reply` returns quietly after every wait
  (transcript, conversation, screenshot, crop) and inside each conversation lock, so a dropped turn never
  writes into the next turn's conversation. A newer turn that is still thinking is dropped too when an
  older reply is still winding down. (`turn.py`)
- **2. Esc in the last moment before the first word is an interrupt, not an error.** A cancel during the
  final prompt's prefill raised `GenerationCancelled` out of `generate()`, which reached `_run_reply` as
  "turn failed": red buddy, empty error bubble. `_generate` now treats it as an interrupt (the turn ends
  as interrupted, like Esc while speaking). `GenerationCancelled` moved to `llm/engine.py` so `turn.py`
  can catch it without importing MLX. (`turn.py`, `llm/engine.py`, `llm/mlx_engine.py`)
- **3. A turn while models load only says "Models are still loading."** The turn ends right there; it
  used to go on and fail with `'NoneType' object has no attribute 'open_conversation'`, which replaced the
  message in the error bubble. `ensure_conversation` also does nothing without a talk engine. Related: a
  turn that failed before its reply started stayed open (`busy` stayed true until the next turn, holding
  back daily summaries and agent work); `_run_reply` now always closes it. (`turn.py`)
- **4. A dropped turn's screenshot stops being read.** `_abandon` now cancels the engine when that turn's
  screenshot, crop or screen line is being read (`Turn.prefilling`). MLX stops at the next 128-token chunk
  and `extend()` swallows the cancel, so the next turn no longer waits up to ~5 s for the old read.
  (`turn.py`)
- **5. A full history drops 5 turns at once.** Dropping any old turn re-reads all of L2 from the end of
  L1 (10 to 25 s of background prefill once a conversation passes 20 turns or ~6,000 history tokens).
  `trim_history(..., headroom=0.25)` now drops down to 15 turns / 4,500 tokens when it has to drop, so the
  rebuild comes every 5 turns instead of every turn. **This changes what the model sees** in conversations
  past 20 turns: between rebuilds it has 15 to 20 earlier turns instead of always 20. Your longest
  conversation so far is 12 turns, so nothing you have used changes. (`prompt/builder.py`, `turn.py`)
- **6. A hung app in front no longer freezes the shell for 6 s.** `AX.focusedElement()` (every turn start,
  and TextInserter's fallback) asked the system-wide element with the default 6 s timeout. It now asks for
  the focused app, gives that app element a 0.25 s timeout, and asks it for its focused element. The audit
  suggested setting 0.25 s as the process-wide default; that would also cut every other AX call short
  (snapshots, drive-mode presses that open a dialog, pastes into slow Electron apps), so only this question
  gets it. (`shell/Clack/AX/AXHelpers.swift`)
- **7. Spoken lines outside a reply no longer raise in the brain.** `SpeechPipeline._segment_started`
  ignores tags that are not its sentence indexes (`Brain.speak` tags its audio `"speak"`, and the player
  keeps the last reply's callback). Typing "agent, ..." while agents are off is answered as a reply
  ("Agents are turned off. You can turn them on in Settings.", with a caption) without creating the
  AgentManager (routine scheduler, MCP connections); an `[AGENT]` tag while they are off does the same
  after the reply. (`tts/player.py`, `turn.py`)
- **8. The British voices use British pronunciation.** `KokoroTTS.lang_for` picks Kokoro's `"b"` pipeline
  for `bf_` / `bm_` voices. `bf_emma`, `bf_isabella`, `bm_george` and `bm_lewis` now sound different, which
  is the point. Choosing one in Home builds the British pipeline right away (`KokoroTTS.prepare`), so its
  first sentence isn't late. (`tts/kokoro.py`, `runtime.py`)
- **9. The shell keeps the focused field on every turn.** The turn -> focused element cache was cleared
  entirely past 30 entries, including the turn just added. `rememberFocused` keeps the 30 newest and drops
  only the oldest; typed and 3D-click turns are now counted too. (`TurnController.swift`)
- **10. Background tasks keep a reference.** New `tasks.spawn` holds each fire-and-forget task until it is
  done; it replaces the bare `asyncio.ensure_future` calls in `turn.py` (speech callbacks, overlays waiting
  for grounding) and `server.py` (live setting changes). ruff RUF006: 7 hits -> 0. (`tasks.py`)
- **11. Daily summaries get written.** Besides the 30-idle-minutes and new-day triggers, the summarizer now
  runs once after startup, as soon as the models are ready and nothing has happened for a minute. Only past
  days without a summary are summarized (at most a week back), at background priority, and it stops between
  days if a turn starts. (`memory/summarize.py`)
- **12. Smaller ones.**
  - *Agents, idle swap to Quality and back* (off by default): both now finish the switch
    (`Brain.finish_profile_switch`: startup steps done, idle, HelloAck), so the menu bar no longer stays on
    "Warming up". The talk conversation opens on the next turn, not while a job uses the model. Home's
    profile switch uses the same helper, unchanged. (`server.py`, `agents/loop.py`)
  - *Agents, drive kill switch*: only pending drive actions get a `DriveResult` (with their own request id);
    a pending screenshot request is left to the job's cancellation. (`agents/loop.py`)
  - *Home History*: `?day=` is parsed as a date before it names a folder; anything else is a 400, not a 500.
    (`home_api.py`)
  - *No display*: `Displays.forTurn()` returns nil instead of force-unwrapping; turns don't start and an
    agent screenshot request gets an error reply. (`Displays.swift`, `TurnController.swift`)

**Files**
- Brain: `turn.py`, `tasks.py` (new), `llm/engine.py`, `llm/mlx_engine.py`, `prompt/builder.py`,
  `tts/player.py`, `tts/kokoro.py`, `runtime.py`, `server.py`, `memory/summarize.py`, `home_api.py`,
  `agents/loop.py`.
- Shell: `AX/AXHelpers.swift`, `App/TurnController.swift`, `Capture/Displays.swift`.
- Tests: `test_interrupt.py` (8 new), `test_memory.py` (3 new), `test_agents.py` (2 new), `test_speech.py`
  (1 new), `test_tts_edges.py` (1 new).

**Checked**
- 312 brain tests pass (297 + 15 new); the shell builds with no warnings and its 34 tests pass. ruff
  (F, E9, B) finds nothing new in the changed files.
- The new interrupt tests run against unmodified HEAD fail exactly as the audit describes: a reply
  generated after Esc or a new chord while thinking, `turn_failed` with an empty message, the prepare step
  started while loading, the next turn waiting 5.0 s for a dropped screenshot (now under 0.5 s), agents
  created while off.
- End to end against real brains (9B, Kokoro, Parakeet; a scratch data folder, voice off), the same
  scripted shell against this version and against unmodified HEAD:

  | Scenario | HEAD | Now |
  |---|---|---|
  | Typed turn while models load | "still loading" **and** `turn_failed: 'NoneType' object has no attribute 'open_conversation'` | "still loading" only |
  | Esc 0.4 s after letting go (screenshot still being read) | answered anyway: 4 sentences, status speaking | nothing said, status idle |
  | New turn 0.6 s after letting go | old turn answered (2 sentences), then the new one | old turn silent, new one answered |
  | Esc 0.4 s / 1.0 s into reading a long question | `turn_failed` with an empty message, status error (twice) | interrupted, status idle, no error (twice) |
  | Next turn's screenshot read done, after a turn dropped mid-read | 9.5 s (baseline 5.2 s) | 6.2 s (baseline 5.3 s) |

  The last row keeps about 0.9 s over the baseline. Traced afterwards (10 drops at 0.3 to 4 s into the
  read): the next turn starts reading the moment the dropped turn's running MLX job ends, and the rest of
  its read matches the baseline. The cancel is only checked between jobs. A drop in the first ~1.5 s lands
  in the vision tower, which runs as one 1.3 to 1.8 s job, and costs 0.5 to 1.6 s. A later drop lands in a
  128-token chunk (~0.67 s) and costs 0.05 to 0.6 s. Evaluating the tower in pieces (27 blocks of ~48 ms)
  gives bit-identical features at the same speed; splitting it into interruptible jobs is entry 21.
- British voices on the real Kokoro model: "I can't find the schedule for the water tomato." reads
  `kˈɑːnt ... ʃˈɛdjuːl fɔː ðə wˈɔːtə təmˈɑːtQ` with `bm_lewis` (American: `kˈænt ... skˈɛʤˌul fɔɹ ðə
  wˈɔTəɹ təmˈATO`), word timings still come back for the captions, and the "Language mismatch" warning is
  gone.
- `build/Clack.app` rebuilt (release) and signed with "Clack Dev".

**Not checked:** bug 6 needs a hung app in front; the change was made by reading the AX API, not
reproduced. The British voices were checked by their phonemes, not listened to. Bugs 9, 10, 12 (agents,
no display) are covered by tests or by reading only; they need conditions that weren't set up here.

## 21. A dropped turn no longer holds up the next one for the rest of its vision pass

*2026-11-27, not committed yet*

**What was wrong.** After entry 20, pressing again right after letting go still made the next turn's
screenshot read take about 0.9 s longer than normal. Traced on the real brain (10 drops at 0.3 to 4 s into
the read): the next turn starts reading the moment the dropped turn's running MLX job ends, and the cancel is
only checked between jobs. The vision tower ran as one job of 1.3 to 1.8 s, so a drop in the first ~1.5 s
(let go almost at once, the common case) cost 0.5 to 1.6 s. A later drop lands in a 128-token prefill chunk
(~0.67 s) and costs 0.05 to 0.6 s.

**What changed**
- **The vision tower runs in pieces** (`llm/mlx_engine.py`). `_prefill` reads each new image first, as a
  series of worker jobs: the input stage, then 4 blocks at a time (27 blocks of ~48 ms on the 9B), then the
  merger, with the conversation's cancel check before each one, like prefill chunks. The longest job drops
  from 1.1 to 1.4 s to 0.16 to 0.2 s, so a cancel waits at most about that, and speech jobs (top priority)
  can cut in between pieces too. The steps (`vision_begin` / `vision_blocks` / `vision_finish`) are mlx_vlm's
  own Qwen3-VL forward pass evaluated in parts; the features are bit for bit the same. Cached images skip the
  tower as before.
- **The pieces queue each other on the worker thread** (`MLXWorker.run_steps`, `mlx_worker.py`). A first
  version awaited each piece from the event loop; under memory pressure the brain's loop stalled once for
  0.8 s with the GPU idle between two pieces (a stall a single long job used to hide). `run_steps` runs a
  generator one `yield` per job and the worker queues the next step itself, at the same priority, so more
  urgent jobs still cut in but the event loop is only involved at the start and the end.
- **Only when it is the code the pieces mirror.** The split is used for mlx_vlm's Qwen3-VL vision tower
  (which Qwen3.5 uses unchanged) when the installed `VisionModel.__call__` is exactly mlx_vlm 0.8.1's
  (source fingerprint, checked at load at no model cost). Any other model or a changed mlx_vlm reads each
  image in one job, as before, and logs it. A behavioural check at load (pieces against one call on a test
  image) was tried first and dropped: the image processor's 256-patch minimum made it cost about 0.5 s of
  every brain start.

**Files**
- `brain/clack_brain/llm/mlx_engine.py`, `brain/clack_brain/mlx_worker.py`.
- Tests: `brain/tests/test_vision_split.py` (new, 13 tests). On a tiny random Qwen3-VL tower: bit-identical
  for 1, 2, 4 and 6 blocks per piece; a cancel between pieces stops at the next piece and caches nothing; cache
  hit; fallback; the installed mlx_vlm is the mirrored one; the load check. `run_steps`: each step is its own
  job and urgent work cuts in between; an exception stops it; cancelling the awaiting task stops it.

**Checked**
- On the real 9B, through the engine: features from pieces and from one call are bit-identical for
  1024x640, 1024x672, 640x1024 and 768x768 screenshots.
- `bench/diagram_pointing_eval.py --stages ground,zoom640@384` (greedy, run with its results in a scratch
  folder), against an untouched copy of the code before this change: all 40 grounded and all 40 zoomed points
  identical. This covers the screenshot read and the zoom crops.
- Cost: alternating the two paths on 24 screenshots, median 1364 vs 1349 ms and best 1355 vs 1340 ms. That
  is about 15 ms per screenshot for the 9 evaluations instead of 1, about 0.3% of a 5.2 s screenshot read.
  Brain start unchanged: 9B load 5.27 s vs 5.32 s (medians of 3, fresh processes).
- The drop sweep again (instrumented real brain, memory pressure normal throughout). How long the next turn
  waits for the dropped turn's running job:

  | Drop lands in | Before | Now |
  |---|---|---|
  | the vision pass (drops at 0.3 / 0.8 s) | 1177, 1010, 1558, 636 ms | 124, 88, 21, 101 ms |
  | a prefill chunk (1.5 to 4 s; unchanged) | 52 to 593 ms, mean 334 | 30 to 585 ms, mean 253 |

  End to end, the re-press's extra time over its own baseline for the early drops went from 1007 to 1594 ms
  to 84 to 442 ms. The rest of the extra is the re-pressed turn's own read running 0.1 to 0.4 s slower than its
  baseline in some pairs, which the old code shows too (+114 and +213 ms on its 0.8 s drops).
- 325 brain tests pass (312 + 13 new).

**Not changed:** the 128-token prefill chunk. A drop during the chunk phase still waits for the rest of
that chunk (~0.3 s on average). The chunk size was chosen in Phase 0, and smaller chunks would slow every
screenshot read.

## 22. Quick actions: open an app, read the calendar or reminders, inside the answer

*2026-12-16. The protocol, shell and fixtures were committed in `e5658c5`; the brain side, tests, benchmarks
and docs are not committed yet.*

**What was asked.** Can Clack do things on the Mac, still fully locally, and fast enough to use? For
example "open my calendar and tell me what I have to do today" should open Calendar and then go through the
day.

**What was there.** The Phase 6 agents could already read today's calendar and click around (drive mode),
but only as a background job: the answer first says one sentence and writes `[AGENT:...]`, then a separate
tool loop with its own ~2,000-token prompt runs at background priority, and the result lands on a card.
That was measured at 14 to 23 s for one tool call (`docs/reports/phase-6.md`). Its calendar read also
used an AppleScript `whose` query, which is slow and misses repeating events.

**What sets the speed.** Reading a new screenshot costs the 9B 6 to 9 s (1,040 image tokens). Text costs
about 195 tokens a second. So the fast path never looks at the screen again after acting: the data comes
from the Mac (EventKit), and pointing on the opened app uses the text on screen.

**What changed**
- **The words decide, with no model call** (`actions.py`: `intent`, `direct_open`, `asks_to_open`):
  - **A plain question about the calendar or reminders** ("open my calendar and tell me what I have today",
    "any meetings on Friday?", "read me my reminders"; not how-to questions or plain mentions):
    1. Clack says "Let me check your calendar." (or "Opening your calendar.") itself, as soon as the words are in.
    2. It reads the data, and opens the app if the words say to.
    3. It stops reading the screenshot and leaves it out of the turn (the answer does not need it).
    4. The model's only step is the answer from the data.
  - **A plain request to open something** ("Open Safari.", "launch the Notes app"): Clack opens it and says
    "Opening Safari." with no model at all.
  - **Other requests to open something** ("open Spotify and play some jazz") get a one-line note naming
    `[OPEN:...]`, and the model writes it.
- **The system prompt does not mention any of it.** A first version put the rule there (about 170 tokens).
  The pointing A/B against the committed prompt showed grounding unchanged: 32 of 40 points identical,
  ground 15% to 15%, after zoom 45% to 48%. But explanations of the screen drew a new diagram more often: 14% to
  23% of replies; "how does this work" went from 0/14 to 3/14, with every screen the same or worse. Since
  pointing is the main feature, the rule came out, and every turn that is not an action reads exactly what
  it read before.
- **The model can still write the tags itself** (`parse/tags.py`, `turn.py` `_generate` / `_lookup_step`):
  - **`[OPEN:app or https://...]`** opens right away, without waiting for the model.
  - **`[LOOKUP:calendar today|tomorrow|week|<weekday>]` or `[LOOKUP:reminders]`** stops the answer at the tag.
    1. What it has said so far is spoken at once. The chunker holds a first sentence under 4 words until
       more text comes, so it is flushed.
    2. The data is read, and the same answer continues with it as a `<tool_response>` message.
  - Qwen3.5's template writes a past assistant message with the same empty think block as the generation
    prompt, so the next step only reads the new tokens (180 to 290), never the screenshot again.
  - What the model wrote past the tag is dropped.
  - At most 2 lookups per answer. A lookup it already has is ignored (the 9B sometimes writes the tag again).
  - A step that says nothing is asked once more.
  - Esc while reading stops before the next step.
- **The data as the model reads it best** (`format_calendar`, `format_reminders`, `result_text`):
  - **Start time as it is said, plus a length** ("11 am: Design review, 1 hour"). With "11:00 am to 12:00 pm"
    ranges the 9B misread times.
  - **"It is 6:40 pm now" only when the day asked about is today.** With it, a Friday answer said the event
    "already passed since it's Wednesday evening".
  - **"3 reminders still to do"**, not "Open reminders, 3". After "Opening Reminders." the model took that
    for done and said nothing.
  - **The instruction says any item counts, whatever it is called.** "No meetings on Friday" had been said
    over an event not named a meeting.
  - **Past items get a few words each, still by name.** "Say little about them" got "You finished that at
    nine".
- **Pointing on the opened app** (`actions.anchors` / `anchor_for`, `turn.py` auto_point):
  - After an open, the shell sends the new screen's Accessibility elements and the text read off a fresh
    screenshot, with no image to the model.
  - Each item read is placed on the screen text that shows its title, and the buddy moves to it when a
    sentence names it.
  - Coordinate tags written after an open refer to the old screenshot and are dropped.
- **The shell** (`Control/QuickActions.swift`):
  - Reads events with EventKit (repeating events expanded) and open reminders. Access is asked on first use.
  - Opens apps by alias, bundle id, exact name or closest name (`Core/AppMatch.swift`), and http(s) websites.
  - Waits until the app is in front with a window, then reads the screen.
  - For Calendar it presses Cmd+1 or Cmd+2, Cmd+T and Cmd+Right, and only while Calendar is in front. This
    needs no Automation permission.
- **Setting:** `actions.enabled`, on by default, with a Home toggle (Settings > Agents > Quick actions).
- **The agent tools `calendar_today` and `list_reminders`** read through the same EventKit path. AppleScript
  is kept as the fallback.

**Files**
- New: `brain/clack_brain/actions.py`, `brain/tests/test_actions.py`, `bench/quick_action_eval.py`.
- Changed:
  - Brain: `brain/clack_brain/{turn.py,server.py,settings.py}`, `parse/tags.py`, `agents/tools/builtin.py`,
    `home/home.html`.
  - Bench and docs: `bench/fake_shell.py` (`--actions`), `README.md`.
- In `e5658c5`: `protocol.py`, `protocol/gen_fixtures.py` and the two fixtures,
  `shell/Clack/Control/QuickActions.swift`, `Core/AppMatch.swift`, `Core/Messages.swift`,
  `App/TurnController.swift`, `Info.plist`, `Package.swift`, `ClackTests/CoreTests.swift`.
  `QuickActions.swift` changed again since then (bundle ids).

**Checked**
- 355 brain tests pass (334 + 21 new). 49 Swift tests pass (44 + 5).
- With actions off, or for any turn that is not an action, the system prompt is byte-identical to before.
- `bench/quick_action_eval.py --samples 2`, real 9B, made-up data (`bench/results/quick_actions_*`):

  | Version | Should act | Should not act | Notes |
  |---|---|---|---|
  | First version: rule in the system prompt (`try1`) | 6/12 | 4/5 | Refused ("I cannot read your reminders"), opened Preview unasked |
  | Rule reworded, notes, backstop (`v3`) | 24/24 | 10/10 | Hurt explanations (above) |
  | Final (`release`, 22 questions) | 32/32 | 12/12 | |

  In the final run:
  - No refusals, empty answers or invented events.
  - 0 image tokens re-read.
  - The `past` run checks that items already over are still named.
- End to end with `bench/fake_shell.py --actions` against a brain on a scratch `CLACK_HOME` (real speech to
  text, the 9B and the voice; the shell side answered from a made-up day):

  | Question | First audio | First item |
  |---|---|---|
  | "Open my calendar and tell me what I have to do today" | 0.94 s | 3.3 to 3.6 s, buddy on "Dentist" in the opened app |
  | "Read me my reminders" | 1.38 s | 3.1 s |
  | "Do I have any meetings on Friday?" | 1.08 s | 3.1 s |
  | "Open Safari." | 1.37 s, opened | |
  | "Can you open Spotify and play some jazz?" | 1.99 s, opened by the model | |
  | A normal question about the screen | 2.12 s, unchanged | |

  Times are measured from letting go.

**Not done**
- **Not tried in the real app.** Opening apps for real, Calendar's shortcuts, and the Calendars and Reminders
  permission prompts have not been run in the real app. They need the owner's Mac and permissions (see
  below).
- **No new look at an app's screen.** "Open Slack and tell me my unread messages" would need a new image,
  about 3 to 4 s with a window crop.
- **Multi-step clicking stays with the agents**, at 5 to 10 s or more per step.
- **Phrasings the words do not catch go to the model as before.** "Pull up what I've got going on" gets no
  action.

**Owner checks**
1. Build and open Clack, hold the talk keys and say "open my calendar and tell me what I have to do today".
   - The first time, macOS asks for Calendars access. After that, Calendar should come up on today's day
     view and the answer should go through the events, with the buddy on each.
2. Try:
   - "read me my reminders" (asks for Reminders access once).
   - "open Safari" and "open github.com".
   - "how does this work?" on a diagram, which should point as before and open nothing.
3. Times are in `~/Library/Application Support/Clack/metrics/turns.jsonl`: `t_first_audio`,
   `t_resume_first_token`, `canned`, `screen_skipped`, `hops`.

## 23. Clack clicks through apps for you (the act loop), and calendar questions open Calendar

*2026-12-16*

**What was asked.** After entry 22 the owner asked whether they had anything to do on their calendar.
Clack answered from the data, but Calendar never came up. They want Clack to open the app on screen, and,
more generally, "click what is necessary to do the action".

**Owner's decision.** No permission prompts for clicks, not even for send or delete buttons. Moving the
mouse or pressing Esc stops it at once.

**What changed**
- **Calendar and reminder questions always open the app.** "Do I have anything on my calendar?" now opens
  Calendar on the day asked about, the same way "open my calendar and ..." did. "Don't open it" still keeps
  it closed.
- **The act loop** (`actions.py` `do_intent`, `TurnActions.act` / `read_controls` / `do_note`, `turn.py`). An
  order ("turn on dark mode", "open Notes and start a new note that says ...", "add call mom to my
  reminders", "click the blue button") is done step by step:
  1. Clack says "On it." at once, and the model's reply starts with the same words.
  2. The prompt gets a note with the rules and the front window's controls as numbered text lines, such as
     `#18 checkbox "Wi-Fi" (on)`. They come from the Accessibility snapshot taken at the start of the turn.
     The screenshot is left out if it is not read yet.
  3. The model writes a few words and one tag: `[OPEN:app]`, `[CLICK:#n]`, `[TYPE:text]` (or `[WRITE:...]`)
     or `[KEY:combo]`.
  4. The reply stops there. The buddy flies to the control and it is pressed (an Accessibility press, else
     a click). Clack waits 0.5 s, then reads the window's controls again: screen text too when Accessibility
     names fewer than 6, as on web pages.
  5. The result comes back as a tool response ("Clicked option "Dark". Now in System Settings (Appearance):
     ..."), with "Nothing changed on screen" when that is so.
  6. At most 8 steps. It ends when the reply says it is done without a tag.
  - Questions ("how do I turn on dark mode?") still get the pointing walkthrough, and drafts ("reply
    saying ...") still go into `[TYPE]...[/TYPE]`.
  - An order that changes something ("add ... to my reminders") goes to the act loop, not the reminders read.
  - Name-based auto-pointing is off in an act reply: the buddy leads the clicks instead.
- **Taking over.** Drive mode (`DriveSession.swift`, Phase 6) is armed for the reply's clicks and turned off
  when it ends. Its kill switch (mouse moved over 5 pt, Esc, the talk chord) now goes to the reply
  (`TurnOrchestrator.on_drive_killed`): it stops at once and says "Okay, you've got it." Agent jobs still get
  their own kill.
- **Shell:** `action.request` kind `controls` (`App/TurnController.swift` `readControls`). It reads the front
  window's Accessibility elements and makes their ids the ones `drive.action` presses, with an optional text
  read (`with_text`). `drive.result` replies go to the waiting reply (`ShellRequests.owns`).
- **The system prompt is still unchanged.** The rules only go into an act reply's prompt.

**What made the 9B able to do it** (`bench/act_eval.py`: a simulated Mac where System Settings, Notes,
Reminders and Safari are small state machines answering like the shell; the real model and the real
`TurnActions.act`; 8 tasks x 2):
- **At first 3 of 16 were done.** It argued instead of acting ("I can't turn off Wi-Fi from the Safari
  controls you have open"), wrote `[TYPE:...]` for typing, and clicked the same control again and again.
- **Fixes:**
  - "You can open any app and click anything; never say you cannot".
  - Where Mac settings live.
  - A worked example on a task the eval does not test (Do Not Disturb).
  - `[TYPE:text]` accepted.
  - "Nothing changed on screen".
  - The reply starting "On it." (the remaining refusals were all first steps).
- **Now 14 of 16, median 3 steps per task.** Dark mode, Bluetooth, mute, Wi-Fi, a new note with text, and a
  reminder all go through System Settings or the app. The two misses come partly from the simulation: its
  Back button changes nothing, and its address bar ignores typing until it is clicked.
- **Times.** The first step's tag comes 2.4 s after the words are in (median). Each later step is 2.0 s of
  model time. In the app each click adds about 0.45 s of buddy flight, 0.5 s of settling and about 0.3 s to
  read the window, so a 3-step task like dark mode takes about 10 to 13 s. "On it." is said within about
  1 s.

**Files**
- Brain: `brain/clack_brain/{actions.py,turn.py,server.py,protocol.py}`, `parse/tags.py`.
- Shell: `shell/Clack/{App/TurnController.swift,Core/Messages.swift}`.
- Protocol: `protocol/gen_fixtures.py`, `protocol/fixtures/action.request.json`.
- Bench: `bench/act_eval.py` (new).
- Tests: `brain/tests/test_actions.py`, 4 more:
  - Orders vs questions.
  - Controls in reading order with their state.
  - The loop clicking through System Settings with a fake shell (drive mode on, then off).
  - Moving the mouse stops it.

**Checked**
- 359 brain tests and 49 Swift tests pass. `build/Clack.app` builds and signs.

**Not done**
- **Not run in the real app on real windows.** How each app exposes its controls through Accessibility is
  only known once the owner tries it.
- **Apps that name little through Accessibility** (some Electron apps, canvases) fall back to clicking
  screen text, and the model never sees an image during the loop.
- **Menus in the menu bar are not listed.** Keyboard shortcuts (`[KEY:cmd+n]`) cover the common ones.

## 24. One model, and doing things that really get done

*2026-12-21, not committed yet*

**What was asked.** Keep only the 9B (plus the small models for dictation, hearing and voice) and drop the agents. Fix
the audit's issues, above all Clack saying it did things it had not, and clicks landing on the wrong thing. Give the
model fast text about the screen instead of screenshots, for longer tasks. Scroll, drag, right-click, menus. Ask before
harmful actions only. A glassy cursor.

**Removed**
- The agents package (jobs, routines, MCP, web fetch, AppleScript and shell tools), the Quality profile and the
  Ollama engine, their Home pages, menu items, protocol messages and tests. 10 Python packages fewer.
- With them went the audit's worst hole: AppleScript `do shell script "rm -rf ..."` ran without asking.

**Doing things** (`brain/clack_brain/act.py`, rewritten)
- **Its own short conversation** (`prompt/act_prompt.md`, about 640 tokens) and one action per reply, which has to
  start with "Action:". No refusals, nothing to claim.
- **Results go back as tool responses.** As plain user messages, Qwen's template re-rendered the earlier steps, and every
  step read the whole task again (120, 164, 218 ... tokens). Now 40 to 90 per step.
- **What Clack says comes from what the shell did**, never from the model, until the last sentence. "Done" is
  checked: nothing done yet, last step failed, nothing changed, or the switch is still wrong -> not accepted.
- **First steps without the model** (`intent.py`): web searches as links, settings on their own page
  (`x-apple.systempreferences`), "open X and ...", and switches in view (left alone when already right: the model once
  turned Bluetooth off and on again).
- **Orders are recognised in ordinary speech:** greetings, fillers and stutters are cleaned first. If the talk model still
  claims or refuses an action, that sentence is never spoken and the act loop does it.
- **An `[OPEN]` in a talk reply is never run.** Text on the screen got the 9B to write one in 1 of 8 replies.

**The screen as text** (`shell/Clack/Capture/ScreenReader.swift`, `brain/clack_brain/screen_context.py`)
- Capture until it stops moving, compare with the last look, read only what changed with Vision, and take the
  Accessibility tree, menus and focused field at the same time.
- Measured on this Mac's own screen (1920 x 1080): first look 543 ms cold (now taken while the user talks), then
  44 ms when nothing moved, 148 ms with settling. 69 of 72 lines the same as a full read.
- Merged in the brain: names for nameless icons, clickable text where Accessibility has nothing, "near" for repeated
  names, fixed numbers for the whole task, only changes after each step, "not on this screen" for missing words.

**Clicks that land** (`Control/DriveSession.swift`, rewritten)
- Before every click: right app in front, same name still there (followed if it moved, looked up again if the list
  was rebuilt), nothing of another app on top. Otherwise nothing is clicked and the model is told why.
- New: double-click, right-click, drag, scroll, menu commands without opening the menu.
- Typing no longer blocks the main thread, so Esc and the mouse stop it between characters. The mouse brake needs
  25 pt instead of 5.
- After an app opens on another display, the look follows its window.

**The guard** (`brain/clack_brain/guard.py`)
- Asks for: delete, money, send, system changes, terminal commands that do more than look, links nobody asked for,
  buttons without a name. Everything else just happens.
- Deleting and paying are refused, not offered, unless the user's words asked for it. "Don't send it" means no send.
- A no ends the task. Passwords are never typed. No prompt button answers to Return.

**Cursor:** tinted glass (86% color, sheen, glint, lit rim), the same shape and size.

**Also:** calendar questions no longer wait for the screenshot when the mouse moved while talking (3.4 to 5.6 s before the
first word in the logs), and understand "tomorrow", "on the 24th", "next month".

**Checked**
- 449 Python and 57 Swift tests. The talk system prompt is byte-identical to before.
- `bench/act_eval.py`, a simulated Mac and the real 9B: 29 of 29 done, 29 honest endings, asked exactly when it
  should 29 of 29. 0.92 s of model time per action (about 2 s before), 3.3 s per task (median).
- The 11 `h_` tasks were written after tuning. On their first run 10 were done; the miss typed two texts into one
  field, and one set out to trash a file nobody mentioned (the guard asked). Both are fixed in code, so later runs are
  no longer a blind test.
- Spoken end to end (`bench/fake_shell.py --actions`, real speech to text and 9B, simulated Mac): "turn on dark mode"
  done 0.64 s after letting go, plus the real app's own time.

**Not checked**
- **Real apps.** Accessibility is not granted to the terminal this was built from, so no real click, drag or menu
  command has been made yet.
- Apps drawn as one picture give the loop nothing to click. It never sees an image.

## 25. Do it, don't explain it

*2026-12-21, not committed yet*

**What was asked.** Told to do something, Clack often explained how to do it. It should say "On it" and do it; explaining is
for questions only.

**Why it happened** (the owner's own log). Only words that started like a plain order were done. "No, I want you to go to
YouTube...", "Cleck, we're in Google Chrome right now. I want you to open a tab..." and "No, not YouTube, the actual game"
did not, and everything else was explained.

**What changed** (`intent.py`, `turn.py`)
- **Doing is the default.** Only questions, requests to explain or draw, drafts and chat are talked about. When the words
  do not settle it, the 2B says do or talk (median 80 ms). If it cannot answer in time, it is done.
- The order can be any sentence, and "Clack" may be misheard ("Cleck", "Clock", "Quack").
- Every task starts with "On it."
- "Search up krillion.io" opens that site, also from YouTube. A search stops at the end of its sentence. "A video about X"
  is a YouTube search. "No, not YouTube" repeats the search on Google; other corrections keep the last goal.
- While the 2B decides, the screenshot read pauses and goes on from there for a question.

**Checked.** `bench/intent_eval.py`: 68 of 69 phrases right (miss: "bigger text please"). Spoken end to end: "clack, search up
krillion.io" opened it 0.3 s after letting go (simulated Mac).

## 26. Long and confusing tasks: see, plan, watch, check

*2026-12-21 to 22, not committed yet*

**What happened.** Asked to play Wordle, Clack got into the game and typed "crate", the right move. The shell refused (no
text field had the focus) and `act.py` answered "Click one of these first: Address and search bar". It obeyed, left the
game, typed the same address eight times and used up its 30 steps.

**What was missing, for any task:** it never saw the screen, could not press keys without a field, did not know the page
from the browser around it, had no plan, and nothing noticed that it was getting nowhere.

**What changed.** No site or app is described anywhere in the code; the per-app tips from entry 24 are gone (one misled it).
- **Two gears** (`act.py` run, `intent.is_long`). Obvious orders stay fast (about 1 s per action). Anything else, or a simple
  order not done after 6 steps, starts with a small picture of the window and a plan in the model's own words: how this
  screen is used, what to do, what will show it is done. The plan is kept when a long task is folded up.
- **`[KEYS:...]`** presses keys on the page itself. If the page only takes its own on-screen keys, those are clicked.
- **Page and browser apart.** Browser controls are listed separately and are not clicked or typed into by mistake.
- **Numbers on the picture** (`vision/shapes.py`, OpenCV, 2 to 17 ms): nameless things (board squares, tiles, icons) get a number to
  click, and controls show the number they have in the list.
- **Results that mean something:** a new order of rows, "18" (was "17") under the same number, where the picture changed when
  the list did not, what is further down out of sight, a ring where the last click by place landed.
- **Watching itself** (`_watch`): actions without effect, circles, repeated tries. It looks again, rethinks, and in the end
  says it is stuck.
- **Done is checked against a picture,** and "won" must be what the screen says.
- Elements below the window's edge are no longer clickable targets (a click there hit another window).

**Checked**
- `bench/long_eval.py`: 18 small apps, each used differently, drawn as real pictures. First blind runs: 0/3, 2/3, 0/3, and 2/3
  for the last set, which was not tuned on. The 14 tuned tasks run again on the final code: 13 done outright, 1 (sorting) done but
  cut off by the time limit; flashcards finished with wrong answers and was not run again.
- `bench/act_eval.py`, short tasks: 26 of 29 in the last full run, 7 of 8 in a rerun of the problem cases after fixes. 0.9 to 1.0 s per
  action.

**Limits**
- **Wordle is played properly and mostly lost.** The 9B reads the answers but is poor at finding a word that fits them.
- A long task takes 2 to 8 s per action, more while the Mac swaps.
- Not tried on real apps after this change.

## 27. Tasks that go on after the first step

*2026-12-22, not committed yet*

**What happened.** "Go to Google Chrome and search up Wordle and do today's Wordle" searched Google for "Wordle and do today's
Wordle" and ended. So did "Go to Wordle and do the game" ("I couldn't find an app called Wordle"). The plan from entry 26
never ran: the shortcut that opens a search without the model took the search for the whole task.

**What changed**
- **The shortcut only ends a task when nothing else was asked** (`intent.split_search`, `_later`). Any verb after "and", "then" or a
  comma, and any later sentence, is work left to do. When the words do not say where the search ends, the model reads them.
- **A correction keeps the task**: "No, I meant search up Wordle" still plays it.
- **A name that is no app** is searched for on the web, and the task goes on.
- **Where it is, in two lines** (`act.py` _progress): the plan ends in numbered steps, and every message of a long task says which
  step, what was done since, what comes after, and how the last action went. `[NOTE:...]` carries facts to another page or app.
  The action limit counts from the last step reached (70), at most 250 replies.
- **Values say what they belong to** (`screen_context._owner`): prices in a grid were listed after all the names, and the $19 mug
  went into the cart as the cheapest.
- **`[WORDS:...]`** (`words.py`) looks up words that fit clues. General: crosswords, hangman, word games. No game is described.
- **No repeating itself:** a thought after an action without effect starts by saying so; the same reply twice, or a thought that runs
  on, is followed by "only the action".
- **Endings:** "won" needs a sign on the screen ("correct" on one square is none), and a loss has to be said as one.

**Tried and dropped.** Refusing "done" while the list had steps left. One action often finishes several steps, and the model
then did them all again (typed the e-mail twice, spoiled a right sum). The list is now only named in the picture check.

**Again:** nearly every failure was the loop telling the model something untrue. "Still to come: type the e-mail" when it was typed;
"nothing changed" when the same text had been typed twice; "work it out from the answers" before there was an answer.

**Checked** (simulated apps, real 9B)
- "Search, then do it" (`long_eval.py --tasks chain`): 1 of 5 before. After: 8 of 8 in kind (the 5, plus 3 not used while tuning), over the
  last runs of each; single runs still fail now and then.
- The 17 older long tasks: 14. Misses: sorting a list, flashcards (types the English word), the unit converter (passes some runs).
- `act_eval.py`: 27 of 29, 1.1 s per action.
- Wordle always gets played from the spoken sentence; it wins roughly half to two thirds, in 1 to 3 minutes.

**Limits**
- Not tried in the real app. When the Mac swaps, a step takes 5 times as long.

## 28. Half the memory

*2026-12-22, not committed yet*

**What happened.** Clack took 15 to 17 GB on a 24 GB Mac. `bench/memory_eval.py` (new: the real server, eight turns with a new
screenshot each) showed 19.3 GB. 7.8 GB of that was memory MLX had freed and kept: its limit is 24 GB by default.

| | Before | After |
|---|---|---|
| After loading | 12.2 GB | 8.1 GB |
| In use (median over 8 turns) | 19.2 GB | 8.9 GB |
| Highest | 19.3 GB | 9.9 GB |
| Release to first audio | 4.4 s | 4.0 s |
| Reply speed | 11.9 tokens/s | 13.3 tokens/s |

**What changed**
- **Freed GPU memory is capped** at 0.3 GB (`gpu_memory.py`).
- **Speech recognition at 8 bits**: the same text on 24 of 24 clips, 0.8 instead of 1.3 GB, 101 instead of 144 ms.
- **The 2B is loaded when you start to dictate** (0.9 to 1.5 s, while you speak) and dropped after 5 minutes without dictation, and its
  image half (0.66 GB) is never loaded. "Do it or talk about it?" is now asked of the 9B: 69 of 69 phrases, 0.3 s instead of 0.1 s.
- **The voice is computed in stages** (`tts/kokoro.py`): a long sentence needs 0.7 instead of 1.8 GB for a moment.
- **No PyTorch** (`pyproject.toml`): it only came along with a spaCy add-on that is not used. 0.4 GB of memory, 0.7 GB of disk.
- **Unloading a model frees it.** `MLXEngine.unload` kept a second reference, so nothing was given back.
- Smaller: the second copy of the prompt's start is read from disk when needed; 2 instead of 6 screenshots' pixels are kept.

**Tried and dropped**
- The 9B's image half at 8 bits: 0.3 GB less, but slower, and parts of a screenshot came out quite different (cosine down to 0.57).
- Speech recognition at 4 bits: 5 of 24 clips changed.

**Checked.** All tests; `act_eval` 27 of 29 as before; dictation word errors as before (0.9 to 1.9% with either version).

**Limits.** Measured on the 24 GB Mac with a simulated shell, not on a 16 GB one. The Swift app's own memory is not in these numbers.

## 29. What Clack sees is true: it waits for the reaction, not for the first quiet moment

*2026-12-22, branch `actions-v2`, commits 83525df to 2b55e63. The whole record with every number: `docs/reports/actions-v2.md`.*

**What happened.** After a click Clack looked again as soon as the screen held still. An app that needs 150 ms or more to react was still showing the old screen then, so
the model was told "nothing changed", clicked again, and undid its own work. No test could see it: the simulated apps answered at once.

**Shown first.** A lag simulator (`bench/lag.py`) and a player that makes no mistakes (`bench/policy_eval.py`, rules instead of the model): with 150 ms of lag it
finished 7 of 25 tasks, with 600 ms one.

**What changed**
- **A picture before the action, then a reaction, then quiet** (`Core/Reaction.swift`, the same rules in `bench/reaction.py`, played against the same traces). Signs are pixels,
  Accessibility notifications, focus, title, menus and loading. The outcome has four names: it worked, something else changed, still loading, nothing.
- **The clicked button does not count.** It lights up and takes the focus at once; what it does comes later. In the first run on a real Mac "Add to cart" was pressed four times for that.
- **Chrome and Electron show their page elements** (`AX/WebAccessibility.swift`): 0 to 316 elements at the first look, and the switch is put back afterwards.
- **The screen text keeps its structure**: areas, one line per row with its buttons, names for icons, nothing from behind a dialog. 931 to 557 tokens for a mailbox.

**Result.** The perfect player: 25 of 25 with any lag up to 1.5 s, with pages that take 5 s, with a third of the reads unanswered, and next to things that never stop moving. No false claims in any run.

**Tried and dropped.** Believing the element list when only the pressed button looks different: at 3 s of lag that news belongs to the action before, and clicks were doubled.

## 30. Everyday commands are done, not clicked

*2026-12-22, commits f773cb4, 58e6822, 0950371*

Reminders, events, notes, files, volume, dark mode, Wi-Fi, music, timers, screenshots, windows, tabs, quitting apps and e-mail drafts go straight to macOS, are read back, and can be undone.
Code takes the words apart (`direct.py`, `when.py`); the 9B copies fields or picks from fixed answers when it cannot, and code checks both.

**What went wrong on the way.** On 282 phrases of my own the parser was right every time. On 377 the 9B wrote it was right for 40%, and 12% were wrong: "set a reminder for me in 30 minutes to move the laundry" lost
its time. The commands were understood, the politeness around them was not. It comes off first now: 89% by code alone, 95% with the model, 0.5% wrong. **A rule set must be tested on words its author did not choose.**
And the other way round: 146 phrases that only sound like commands. The wider net first wrote a note "copy the first paragraph into a note".

## 31. The loop acts first, writes only what exists, and reads ahead

*2026-12-22, commits 9d32210, 073414e*

- **From text at once.** A picture and a plan (9 s) only for games and drawings, or when two actions in a row did nothing. Several fields and boxes in one reply.
- **"Done" is checked in code**: "deleted" needs a step that deleted, every part of the goal needs a trace, a text that is only typed is not "added". Faster replies had made false claims
  more likely (3 of 29) until this was in.
- **The model writes only actions that exist** (`llm/guide.py`): this screen's numbers, this app's menu commands. **It corrects, it does not overrule**: held strictly to the list, it pressed "View > Reload Page" six times to mute
  the Mac, because the command it wanted was not there. Below 30% agreement it may write its wish, and is told what there is instead.
- **The screen is read while you speak**, once the first words sound like an order (158 of 160 orders, 0 of 70 questions).
- **What worked is remembered** by meaning (`routines.py`) and done again without the model. Tasks with typed text are never kept.
- A token read costs 9 ms here and a token written 70, so what is certain is not written by the model, and the steps are as short as the chat format allows.

## 32. Things that go wrong around Clack

*2026-12-22, commits 9b79b27 to e3c17d6. Each was caused on purpose; the table is in `docs/reports/actions-v2.md`, part 10.*

- **Files.** One damaged byte in the settings or the memory kept Clack from ever starting again (10 of 14 kinds of damage). They are read tolerantly now, written in one step, and what nobody can read is kept as `.damaged`.
  Checked on a disk that is really full: it says so, stays up, and starts again.
- **The brain** is asked every 5 s whether it is there. If it crashes it is back after 1.4 s without its models; if it hangs it is ended with everything it started. The user hears if an answer or a task was lost.
- **No sound output** used to mean "speaking" for up to five minutes, without a word or a caption. Now the words are shown.
- **Clack itself disappeared** from the menu bar when a process it had just started was gone already (SIGPIPE).
- **The clipboard** came back 250 ms after a paste; a slower app pasted the old one. It is lent until it was read.
- **Permissions** that are missing or taken away are named, with where to turn them on. Before, a turn without the microphone recorded silence and ended without a word.
- **Installing**: a stalled download never ended, and an update that was interrupted could leave no app at all.
- **Privacy**: the brain's token was on its command line, readable for every user of the Mac; what was said and typed was in the log. Neither is any more. "Save a bug report" collects versions, numbers and logs with names, files, addresses and
  quoted text taken out.
- **Messages** are sentences, whole, on the screen, as long as it takes to read them, and VoiceOver says them.

**What I would do differently.** Two sides that talk to each other were tested against a pretend other side, and the pretence was kinder than the truth: opening a file would always have been reported as
failed. What one side really sends now lies in a file that the other is tested against.

## 33. What the tuned suites hid

*2026-12-23, commits 8dff8ad to the end of the branch. Numbers in `docs/reports/actions-v2.md`.*

The suites said 87 of 87. Twenty-five apps that nothing had been tuned on said 17 of 25. Those failures stay sealed; 52 new practice jobs (`bench/practice.py`) were written to find the reasons, and most of them were not the model:

- **It never got what the user said.** The function that finds the order in a sentence was also used as the goal: "I took my pill this morning, mark it" arrived as "mark it". The benchmark passed the whole sentence, the app did not.
- **The clean-up of speech turned a meaning around**: "no more notifications" arrived as "more notifications", "right click the file" as "click the file". Small words go only before a comma or an order now.
- **A table was a heap of words.** Rows are found by how the lines are built, and a changed row is told whole.
- **The checks denied the truth.** "It leaves from platform 7" was refused because nothing had been clicked. "Nothing was removed", after "Clear finished", made it tick off what was not finished, to have something to clear.
  A check that is wrong does more harm than none: every one of them asks once, and says what it saw.
- **It took something else.** The Oak room was taken, and it booked Birch. A press in a line that fits the goal less well than another is questioned once, and what was never on any screen of the task cannot be "done".
- **One thought first**, but only when the words do not point to exactly one thing: 26 of 30 instead of 21, for 1.7 s. A thought before every step was slower and worse.

The held-out apps, measured again after each of the two practice sets: 64 of 75, then 68 of 75, and 72 of 75 honest both times. Nobody has looked at what fails there.

**What I would do differently.** Write the set that nobody may look at first, and measure it early, not at the end: a suite one works with turns into a list of what already works.

## 34. Small things that were wrong for a long time

- Dates in words: "the twenty first of May" was today at 20:00, "a reminder for twenty minutes" too.
- A dictionary request without entries emptied the dictionary (`bench/fuzz.py`: 11,000 broken messages for the local server).
- `... | grep -q` under pipefail fails now and then: the release build stopped at random, and a development build could be signed ad-hoc, after which macOS forgets Clack's permissions.

## 35. What eight hours of use showed

*2026-12-24, commits cde8365 to the end of the branch. `bench/soak.py`; numbers in `docs/reports/actions-v2.md`, "Memory".*

Every short test was green. Eight hours of a restless user were not:

- **12 of 29 broken connections left Clack "speaking" or "thinking"** until the next question. A reply that is stopped quietly says nothing, and nobody set the state. There is one way now for a broken connection, sleep and another user, and it does not
  throw away a question that was begun meanwhile.
- **The brain took 11.3 GB, 12.2 at most**, where the memory benchmark with its 8 turns said 8.9. macOS kept what Clack had freed (0.8 GB), checkpoints kept old copies of the conversation, a table was in memory of which each step reads one row, and the
  dictation model stayed for minutes next to the answers of the big one. Now 7.9 GB, 9.0 at most, in the worst case. The price is 4.5% of the writing speed.

**What I would do differently.** Run the long test first. And distrust the instrument: a script that looked for a leak held on to what it looked at, and showed one that was not there.
