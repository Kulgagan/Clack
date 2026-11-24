# Phase 4 report: memory and 3D

Date: 2026-11-23.

## What was built

**Memory** (`brain/sidekick_brain/memory/`, files under `~/Library/Application Support/Sidekick/`):
- `memory/PROFILE.md` and `memory/VOLATILE.md`. `[REMEMBER:profile|volatile:...]` appends `- fact`; a line with rapidfuzz ratio > 85 is replaced. Answer-style facts go under `## Answer style`. VOLATILE is capped at 40 facts (oldest dropped). `[FORGET:...]` removes the best-matching line if its score is above 70. Memory edits take effect in the next conversation (L1 is built at conversation start), and "new chat" starts one immediately.
- `[SEEN:...]` goes to the turn record, to `screen_log.jsonl`, and stays in L2 as part of the text-only history, which is how "what was I looking at earlier?" is answered. A reply without SEEN is skipped (no extra call).
- Turn records in `conversations/YYYY-MM-DD/<conv_id>.jsonl` with the fields of Section 16.2 (plus the card contents for replay). Metrics in `metrics/turns.jsonl`.
- Daily summaries (`memory/summarize.py`): when a new day starts or after 30 minutes idle, each past day without a summary is summarized (summary role, text only, at most 120 words) into `daily/<date>.md`, in the background and never during a turn. The last 2 go into L1.
- No screenshots or audio are written unless `debug.save_captures` is on (then `debug/` gets the JPEGs and WAVs and the buddy shows a red dot).

**3D** (`brain/sidekick_brain/scene3d/`, `shell/Sidekick/Resources/web/scene3d.html`):
- `[SCENE3D:...]` starts a background `complete()` on the scene3d role (temperature 0.4, presence 0) with `scene_prompt.md` (rules plus a 6-part desk lamp example) and the JSON schema (`schema.json`, used as a constraint on engines that support it).
- `validate.py`: pydantic models for the nine shapes, unique snake_case ids, finite numbers, sizes > 0, 4 to 60 parts. Local repairs that need no model: descriptions trimmed to 25 words, annotations for missing parts dropped, point lists over 64 decimated to 64. Bounding box from rotated shape extents; the scene is scaled and centered into a 10-unit cube and the box is passed for the camera fit.
- One repair round with the validation errors; if it still fails Sidekick says "I couldn't build that model" and shows a card.
- `scene.show` opens a resizable non-activating panel with Three.js (vendored r160) + OrbitControls: drag to rotate, scroll to zoom, right-drag to pan, hemisphere + two directional lights, per-material metalness/roughness, double-sided lathe/extrude, hover glow and tooltip, click to ask (`turn.begin{part_click}` + `ui.part_clicked`), `[FOCUS3D]` pulses the part and tweens the camera over 500 ms, reset view, explode (40% outward), close, part list fallback without WebGL2.
- While a scene is open, L3 includes `[3D model open] <title>. Parts: id (name), ...`. A part click asks "What is this part and what does it do?" and includes the latest screenshot only if it is under 10 s old.
- Scenes are saved to `scenes/<scene_id>.json` and can be reopened from Home > History.

## Measurements

**`bench/scene_eval.py`** (15 prompts, Balanced, Qwen3.5-9B):

| Metric | Result | Target |
|---|---|---|
| Valid after repair | **14 / 15 = 93%** | >= 90% |
| Valid first try | 13 / 15 = 87% | |
| Parts (median) | 14 | 8 to 24 asked |
| Generation time (median) | **122 s** (range 57 to 506 s) | |

The failure (acoustic guitar) had a 65+ point outline and no extrude depth; point lists are now decimated locally, so only the missing depth would fail. Renders of every scene are in `bench/results/scenes/20261123-1949/*.png` and `contact_sheet.png` (made offscreen with `bench/render_scenes.swift`, which drives the real `scene3d.html`).

Quality is what the doc's risk table expected from a 9B: the wind turbine, jet engine, camera lens and heart are recognizable; the DNA "helix" is a stack of rungs, the caffeine molecule is a scatter of atoms, the Eiffel Tower is thin dark lines and the animal cell is an opaque sphere that hides its organelles. Generation time is the bigger problem on this M3: about 2 minutes of decoding at 14 tok/s. The prompt asks for 8 to 24 parts (the doc says 8 to 40) to keep it down.

**Memory scenario** (`bench/fake_shell.py --script`, real brain): "Remember that I prefer short answers." -> "New chat." -> "What is on this screen?" -> "Where is the Save button?" -> "What was I looking at a few minutes ago?"

- The first turn emitted `[REMEMBER:profile:User prefers short answers.]`; `memory/PROFILE.md` gained "- User prefers short answers." under `## Answer style`.
- "New chat." started a new conversation (spoken "Okay, starting fresh."), whose L1 includes that line.
- "What was I looking at a few minutes ago?" was answered from the SEEN lines in L2: "You were looking at a Finder window showing the Example folder ... options like Delete, Edit, Upload, and Export."
- `screen_log.jsonl` received a line for every reply that had a SEEN tag (about half of the 9B's replies include one; Phase 2 table).
- Two 9B quirks seen in this run: in the REMEMBER turn it also re-answered the previous question, so the system prompt now says to answer only the latest request; and the reply after "new chat" was not much shorter, so the owner's manual check of "short answers" matters.

## Deviations

- Scene prompt asks for 8 to 24 parts instead of 8 to 40 (generation time on this machine).
- Over-long point lists are decimated instead of rejected.
- "Drawings saved for replay": 3D scenes and cards are replayable from Home > History; 2D drawings are logged as tags only (as in the doc's feature map).

## Manual acceptance checks (owner)

1. Say "remember that I prefer short answers", then "new chat", then ask something: the answer should be noticeably shorter, and PROFILE.md (Home > Memory) shows the fact under "Answer style".
2. After a few turns in different apps, ask "what was I looking at a few minutes ago?".
3. Ask "show me how a V8 engine works in 3D". After about 2 minutes the 3D panel opens; click a piston and hear an explanation; ask "which part is the crankshaft?" and see it highlighted.
4. Leave Sidekick running overnight; the next day `daily/<yesterday>.md` exists and Home > Memory lists it.
