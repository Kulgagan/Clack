# Phase 2 report: pointing accuracy, circling, drawings, cards, typed questions, walkthroughs

Date: 2026-11-23.

## What was built

- **AX snapshot + snap** (`vision/snap.py`, Section 11.2): candidates within 80 pt or containing the point, containers (> 15% of the display) excluded, score 0.65 label match + 0.35 distance + 0.1 inside, threshold 0.55; CIRCLE snaps to an element covering > 60% of the box (6 pt padding).
- **Grounding pass (new, see findings):** every labeled visual tag is re-asked as a focused question ("Point at 'Export'. Reply only with [POINT:x,y:Export]") on a fork of the conversation taken right after the screenshot. The fork reuses the warm image prefix, so it costs about 25 prefill and 12 decode tokens (about 1 s, interleaved with the reply). The grounded point is used if it is within 400 pt of the reply's own guess, then snapped. It runs as a background task, so the first audio is not delayed; the overlay is sent as soon as it is ready (immediately if its sentence already started). Setting `pointing.ground` (default on).
- **Zoom refine** (Section 11.3, setting `pointing.zoom_refine`, default off for talk, always on for agent coordinate clicks): 512x512 F-pixel crop, focused re-ask, accepted within 200 F px.
- **AX list in the prompt** (Section 11.4, setting `pointing.ax_in_prompt`, default off): up to 60 interactive elements as `#12 button "Export" @ 1180,44`, and `[POINT:#12]` resolves to the element center.
- **Spatial context** (Section 12): the shell records the mouse while the talk chord is held, draws the fading 4 pt paint trail, finalizes strokes on a 300 ms pause or at release, classifies them (`StrokeClassifier`, mirrored by `vision/strokes.py`) and sends `turn.stroke`. The brain crops F (20% padding, 256 to 768 px, multiples of 32, stroke outline drawn on the crop) and appends "[user circled] region ... Image 2 is a zoomed view of it." plus the crop. Image 1 is never modified.
- **Drawings** (`Resources/web/overlay.html`): rough.js on SVG (roughness 1.2, bowing 1), stroke-dash draw-on over 300 ms, circle (padded ellipse), arrow (from 90 pt away, kept on screen), highlight (fades after 2 s), underline, box, numbered badge, the live trail, clear. Labels use the bundled Caveat font (OFL). Everything waits for its sentence (`idx`).
- **Cards**: non-activating panels with title and body (bold and inline code only), placed beside the last POINT or top-right, auto-dismissed 20 s after `speech.done` unless hovered, stored in the turn record and replayable from Home > History.
- **Typed questions**: double-tap Control opens a text box (a panel that becomes key only while you type); the screenshot and AX snapshot are taken when it opens; Enter submits, Esc cancels.
- **Walkthroughs**: prompt rules (one step, point at it, "Tell me when you're ready for the next step"); every turn takes a fresh screenshot, so "next" sees the new state.
- **Pointing eval tooling**: menu bar Debug > "Capture eval sample" saves F + AX snapshot + metadata to `bench/fixtures/pointing/raw/` (gitignored); `bench/make_pointing_set.py` builds questions from titled AX elements plus `manual.jsonl`; `bench/pointing_eval.py` reports raw, grounded and grounded + snapped hit rates (and + zoom with `--zoom`), median distance, per app and per AX/manual subset, and reply-quality counts across `presence_penalty` values.

## Findings that changed the design

1. **Text before the screenshot hurts grounding.** Placing any text before image 1 (even the `[screen] App | Window | Image 1 is WxH | time` line) made coordinates drift; the same line after the image did not. Example, truth (824, 701) on the 0 to 1000 grid: screen line before the image gave (851, 655), after the image (819, 696). L3 is now: image 1 (warmed while you talk), then the screen line, optional element list, stroke crop, 3D line and the transcript. The screen line now costs about 25 prompt tokens at release instead of being warm (about 0.15 s).
2. **Conversational replies give coarse coordinates.** When the 9B writes its sentence first and the tag after it (which it does even when told to put tags first), it emits rounded guesses; asked to reply only with a tag, it lands within a few units. Hence the grounding pass on a fork.
3. **presence_penalty for talk: 0.5** (the doc asked for a 1.5 vs 0.5 measurement). See the table.

## Measurements (`bench/pointing_eval.py --synthetic`)

The real-app set (150+ questions across System Settings, Finder, browsers, VS Code, Xcode, Notes, Slack and a creative app) has to be captured on the owner's screen with the shell's debug item; this terminal cannot capture the screen. The numbers below use 18 questions on synthetic Retina screens (3 button layouts, 3 dense 11 to 13 pt settings layouts) with matching AX elements, full system prompt, talk sampling, image-first order.

| presence_penalty | Raw hit | Grounded hit | Grounded + snapped hit | Median raw distance | No POINT | Tag talk leaked | SEEN present |
|---|---|---|---|---|---|---|---|
| 1.5 | 56% | 67% | 72% | 13 pt | 4 / 18 | 4 / 18 | 8 / 18 |
| **0.5 (chosen)** | 50% | 67% | **78%** | 32 pt | 2 / 18 | 2 / 18 | 9 / 18 |

| Subset (pp 0.5) | Raw | Grounded + snapped |
|---|---|---|
| button screens | 89% | 100% |
| dense settings screens | 11% | 56% |

Before the image-first change, the same eval scored 0 to 22% raw and 33 to 39% after snapping.

**Acceptance (synthetic proxy):** grounded + snapped is 28 points above raw (target: at least 15) and 78% on the AX subset (target: 75%). Dense small-text UIs remain the weak spot; enabling `pointing.ax_in_prompt` or zoom refine is the next lever, and the real-app set will tell which helps.

The end-to-end regression (simulated shell, real brain, 6 turns with AX elements) is reported below.

**End-to-end regression** (`bench/fake_shell.py`, real brain, Kokoro-spoken questions streamed in real time, synthetic screen with AX elements, TTS off because this Mac's audio output had stopped responding, so "first audio" is the first `speech.sentence_start`):

| Run | Turns | POINT inside the target | Notes |
|---|---|---|---|
| Normal turns | 6 | **6 / 6** (all grounded and snapped) | no false interruptions |
| Barge-in (every second turn starts while the previous one speaks) | 4 | 2 / 2 answered turns | the two interrupted turns are logged as "(interrupted)"; the next turn still answers its own question with the right point |

Release to first sentence was 2.3 to 7.7 s (median 3.8 s) in that run, but the Mac was swapping hard by then (9 GB of swap after hours of evals; the identical Phase 0 staged-prefill test ran 55% slower than in the morning). The morning measurement (median 3.1 s) is the representative one; see `phase-1.md`.

## Deviations

- Added the grounding pass and the image-first L3 order (not in the doc; both measured above).
- `pointing.snap` and `pointing.ground` settings were added (both default on).

## Manual acceptance checks (owner)

1. Use Debug > "Capture eval sample" in about 20 windows (System Settings, Finder, Safari or Chrome, VS Code, Xcode, Notes, Slack or Discord, one creative app), write at least 15 `manual.jsonl` targets for apps with poor AX, then run `bench/make_pointing_set.py` and `bench/pointing_eval.py --presence 0.5`. Targets: grounded + snapped at least 15 points above raw, at least 75% on the AX subset.
2. Circle a spike in a chart while asking "what does this spike mean?" (5 cases); the answer should be about the circled region.
3. Ask for something that needs a circle and an arrow; the drawings should appear as their sentence starts and clear 1.5 s after the reply ends.
4. Double-tap Control, type a question, press Enter.
5. Say "walk me through turning on Night Shift"; it should give one step, point, and wait.
