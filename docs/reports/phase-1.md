# Phase 1 report: MVP, talk + point

Date: 2026-11-23.

## What was built

**Shell (`shell/`, Swift, SwiftPM):**

- Menu bar app (`LSUIElement`), onboarding window with live permission status and deep links, `Permissions` checks for Microphone, Screen Recording, Accessibility and Input Monitoring.
- `EventTap`: a listen-only CGEventTap feeding `ChordStateMachine` (Control+Option push-to-talk, 70 ms settle window, tap / hold / double-tap, cancel on key press, Esc observed).
- `MicCapture`: AVAudioEngine to 16 kHz mono PCM16 in 20 ms frames, a 300 ms pre-roll ring buffer armed as soon as the first chord modifier goes down.
- `ScreenCapture`: ScreenCaptureKit capture of the display under the cursor at native resolution, excluding every Sidekick window, JPEG quality 85. All Sidekick panels also set `sharingType = .none`.
- `AXSnapshot`: focused window and open menus (max depth 30, 400 elements, 150 ms budget, visible only), frames in display-local points, `AXManualAccessibility` set once per Electron app.
- `BrainProcess`: launches `uv run --project <brain> sidekick-brain --port 0 --token <random>`, reads `READY port=<n>`, restarts at most 3 times per minute. `SIDEKICK_BRAIN_URL` / `SIDEKICK_BRAIN_TOKEN` connect to a brain you run yourself.
- `BrainClient`: URLSessionWebSocketTask with the bearer token, auto-reconnect.
- Overlay: one transparent click-through `NSPanel` per display (level `.screenSaver`, all spaces, full-screen auxiliary). A `BuddyPanel` carries the buddy cursor, which follows at (+18, +18) pt with a spring and flies along a curved Bezier path (0.35 to 0.7 s, ease-in-out). Its states are idle, listening (pulse plus a mic level ring), thinking (three dots), speaking (glow), error (red blink) and offline. Bottom-center captions show the current sentence only.
- `OverlayManager` applies the timing rule: items with `idx` wait for `speech.sentence_start`, then the buddy returns and drawings clear 1.5 s after `speech.done`.

**Brain (`brain/`, Python):**

- `server.py`: FastAPI WebSocket on 127.0.0.1 only, bearer-token check, binary frames routed to the open turn.
- `turn.py`: the TurnOrchestrator, implementing Section 7.1.
  - The conversation is prefilled (L1) at startup.
  - The screenshot is warmed (L3) while you talk.
  - The transcript is prefilled on release.
  - The previous turn is appended as text in idle time, then the L2 mark moves.
- `llm/mlx_engine.py`: token-diff staged prefill with checkpoints (Phase 0 report). `llm/openai_compat.py` is the HTTP engine.
- `parse/tags.py` + `tts/chunker.py`: the streaming tag parser and sentence chunker. A tag that lands right after the sentence naming it attaches to that sentence; a tag after all text attaches to the last sentence (its `idx` is rewritten so the shell never waits forever).
- `stt/parakeet.py`: offline Parakeet passes with background partials and a near-silence guard. `tts/kokoro.py` + `tts/player.py`: Kokoro synthesis of sentence k+1 while k plays, with `speech.sentence_start` fired from the audio callback at the first sample.
- Interrupt (Esc or a new chord): playback queue cleared in the audio callback, generation cancelled at the next token, `overlay.clear` sent, partial text kept with "(interrupted)". A new turn waits up to 3 s for the interrupted reply to wind down, so its history commit cannot clobber the new turn's warm screenshot.
- Turn records in `conversations/`, metrics in `metrics/turns.jsonl` (all Section 20.1 fields that apply).

## Measurements

Brain only, driven by `bench/fake_shell.py`: Kokoro-spoken questions streamed in real time with a synthetic 2880x1864 screenshot (see Phase 0 section 5 for the per-turn table).

| Metric | Result | Revised target |
|---|---|---|
| Chord up to first audio, median over 4 turns, ~3 s questions | 3.1 s | 3.5 s |
| Chord up to first audio when the image was already warm | about 1.3 s | 1.8 s |
| STT final after chord up | 0.16 to 0.69 s (waits for the running 128-token prefill chunk) | |
| POINT inside the right button (no snapping) | 3 / 4 | |

The final regression run (after the Phase 2 changes) is in `phase-2.md`: 6 / 6 points correct, median 3.8 s, measured while the Mac was swapping heavily.

Memory footprint: the Balanced set (9B, 2B, Parakeet, Kokoro, spaCy) uses about 10 to 12 GB, matching the doc's budget. On this 24 GB Mac with a browser and editors open, hours of evaluation runs pushed swap from 3 GB to 9 GB and slowed the same prefill work by about 55%. If that happens in daily use, closing heavy apps, or replacing the 2B cleanup model with the 9B (saves about 1.7 GB, slower cleanup), are the levers.

Interrupt latency: playback stops at the next audio callback (480-sample blocks at 24 kHz, 20 ms) plus device output latency, so Esc to silence is about 20 to 50 ms after the message arrives. It has not been measured with a real keypress on hardware.

## Tests

`brain`: 125 pytest tests (tags, chunker, coords, snap, strokes, guards, vocab, memory, 3D validation, agents policy, protocol fixtures). `shell`: 22 Swift Testing tests (ChordStateMachine, DisplayMap, strokes, all protocol fixtures decode). All pass.

## Deviations

- The buddy cursor is drawn with Core Animation layers in its own panel instead of SwiftUI, for per-frame control of the spring and Bezier flights and so it can cross displays.
- STT is offline at release instead of `transcribe_stream` (Phase 0).
- `settings.update` (brain to shell) was added to the protocol so hotkeys and captions apply without restarting the shell.

## Manual acceptance checks (owner)

These need a person at the keyboard with permissions granted:

1. Open `build/Sidekick.app`, grant the four permissions, wait for "Ready" in the menu.
2. In System Settings, hold Control+Option and ask "where do I turn on Night Shift?". Expect a spoken answer and the buddy landing on the Night Shift control.
3. Repeat with 10 different apps or questions; at least 6 should land correctly (Phase 1 counts raw pointing; snapping now helps too).
4. Home > Debug shows the median release-to-first-audio over your last 20 turns; compare with 3.5 s.
5. While it talks, press Esc: speech should stop immediately and the drawings clear.
