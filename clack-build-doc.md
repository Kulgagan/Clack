# Clack: Build Doc

A local, screen-aware voice buddy for macOS that lives next to the cursor. It is inspired by HeyClicky, but every model (speech-to-text, LLM, text-to-speech) runs on the user's Mac.

- Working name: **Clack** (rename freely; do not use the HeyClicky or Clicky name, logo or assets).
- Doc version: 1.0 (2026-11-23)
- Target machine: Apple Silicon Mac, **24 GB unified memory**, macOS 14.2 or later
- Languages: Swift (macOS shell app) + Python 3.12 (the "brain")

---

## 0. Instructions for the coding agent

1. **Build in phase order** (Section 21). Each phase has acceptance criteria. Do not start phase N+1 until phase N passes and you have written `docs/reports/phase-N.md` (what was built, measurements, deviations from this doc).
2. **Phase 0 is a measurement spike.** Values marked **[DECIDE IN PHASE 0]** must be filled from measurements on this machine, not guessed.
3. **Reality wins over this doc.** If a library API, CLI flag or model behavior differs from what is written here, check the library's current docs or `--help`, do what actually works, and record the deviation in the phase report.
4. **Everything runs locally.** No cloud APIs for speech-to-text, LLM or text-to-speech. The network is used only for model downloads and, in Phase 6, for agent web tools the user explicitly enables.
5. **Privacy:** never write screenshots or raw audio to disk unless `debug.save_captures = true`. Screenshots live in memory for the length of a turn only.
6. **Tests:** every pure module listed in Section 20.2 gets unit tests. Python: `pytest`. Swift: XCTest.
7. **Style rule from the owner:** no em dashes in any user-facing string, prompt or generated text. Use commas, colons or periods.
8. Keep the `stt/` and `tts/` Python packages free of Clack-specific imports so they can be reused by other local voice projects.

---

## 1. Product summary

Hold a hotkey and talk. Clack takes a screenshot of the display under your cursor, hears your question, and answers out loud. While it talks it can:

- fly a small "buddy" cursor to the thing it is talking about
- circle, underline, highlight or draw arrows on the screen (hand-drawn look)
- show small note cards
- build an interactive 3D model when the answer is a physical object, and let you click any part to ask about it
- type a draft into the app you are in

It also does system-wide dictation with LLM cleanup. It remembers you through plain markdown memory files, and in Phase 6 it can run agent tasks and drive the computer with your permission.

### 1.1 Feature parity map (HeyClicky to Clack)

| HeyClicky feature | Clack phase | Notes |
|---|---|---|
| Push-to-talk voice Q&A about the screen | 1 | Control+Option hold |
| Buddy cursor flies to UI elements (POINT tags) | 1 | Same tag idea as open-source Clicky |
| Captions while it talks | 1 | Bottom of screen |
| Spatial context: draw/circle on screen while asking | 2 | Mouse trail while hotkey is held |
| 2D drawings: circle, arrow, highlight, sketch, hand-drawn look | 2 | rough.js in a transparent WebView |
| Cards | 2 | No web photos in v1 (local only) |
| Typed questions | 2 | Double-tap Control |
| Walkthroughs (step by step) | 2 | One step per turn |
| Dictation: hold Fn+Control, double-tap for hands-free | 3 | |
| Two-model dictation (speech-to-text + cleanup) | 3 | Parakeet + small Qwen |
| Learned vocabulary from corrections (about 20 s window) | 3 | AX value watching |
| Newline collapse, clipboard-safe insertion | 3 | |
| Screen-aware drafting into the focused field | 3 | `[TYPE]` block |
| Memory: PROFILE.md, VOLATILE.md, recent messages, earlier screens, earlier days | 4 | |
| 3D models you can drag and click to ask about parts | 4 | JSON scene spec + Three.js |
| Drawings saved for replay | 4 | 3D scenes and cards replayable; 2D drawings logged only |
| Home window, settings, history | 5 | Menu bar + window, no notch UI in v1 |
| Agents/jobs, permission prompts, drive mode, routines, MCP connectors, Apple Notes/Calendar/Reminders | 6 | Local model tool loop |
| Multiple named personas ("Clickys") | 6b | Optional |
| Proactive morning suggestions, Chrome extension, team skills | Out of scope v1 | |

### 1.2 Non-goals for v1

Windows support, cloud models, photos on cards, multi-display screenshots in one turn (v1 captures only the display under the cursor), proactive suggestions, a Chrome extension.

---

## 2. Hardware and memory budget (24 GB)

### 2.1 Facts that drive the design

- macOS limits how much unified memory the GPU can wire, by default about 75% of RAM, so roughly **18 GB on a 24 GB Mac**. The limit is exposed as `recommendedMaxWorkingSetSize`.
- It can be raised with `sudo sysctl iogpu.wired_limit_mb=<MB>` (resets on reboot; `0` restores the default). Wired memory cannot be paged out, so raising it too far starves macOS. **On this machine never set it above 19456 (19 GB)**, and only for the Quality profile.
- Qwen3.8-27B GGUF sizes (community quants of the official weights): Q4_K_M is about 16.8 to 19 GB depending on publisher (bartowski: 17.77 GB), Q4_K_S 16.71 GB, IQ3_M 13.90 GB, Unsloth UD-Q3_K_XL about 13.4 GB, plus the vision projector (mmproj) at about 0.9 GB.
- Qwen3.5-9B at 4-bit is about 6 to 7 GB including vision.
- Parakeet TDT 0.6B: about 1.25 GB on disk, about 3 GB peak memory.
- Kokoro-82M: about 170 MB.

### 2.2 Budget

| Component | Balanced (default) | Quality (opt-in) |
|---|---|---|
| Talk/vision LLM | Qwen3.5-9B, 4-bit: ~6.5 to 7 GB | Qwen3.8-27B, IQ3_M or UD-Q3_K_XL + mmproj: ~14.5 to 15 GB |
| KV cache + recurrent state (16K ctx) | < 1 GB | ~1 GB (only 16 of 64 layers use full attention) |
| Cleanup LLM | Qwen3.5-2B, 4-bit: ~1.5 GB | same |
| Speech-to-text | Parakeet TDT 0.6B v2: ~1.3 GB (peak ~3 GB) | same |
| Text-to-speech | Kokoro-82M: ~0.2 GB | same |
| **Total for Clack** | **~10 to 12 GB** | **~18 to 19 GB** |
| Left for macOS, browser, Xcode | ~12 GB (comfortable) | ~5 GB (close heavy apps) |

### 2.3 Rules

- **Exactly one big LLM is resident at a time.** Profiles are switched explicitly; there is no per-request routing between the 9B and the 27B on 24 GB. Per-request routing is enabled automatically only when `hw.memsize >= 48 GB`.
- Switching to Quality unloads the 9B first, then loads the 27B. Show a "Loading quality model..." status, and refuse to switch if `memory_pressure` reports warn or critical.
- Quality profile setup screen shows the exact sysctl command and explains the risk. Clack never runs `sudo` itself.
- **Do not use any repo named "Qwen3.8-9B".** There is no official 9B Qwen3.8. Those repos are third-party distillations of Qwen3.5-9B, and their naming is disputed on Hugging Face.

---

## 3. Models and profiles

### 3.1 Roles

| Role | Balanced | Quality | Thinking |
|---|---|---|---|
| `talk` (voice answers, tags, vision) | Qwen3.5-9B | Qwen3.8-27B | off |
| `scene3d` (3D JSON generation) | Qwen3.5-9B | Qwen3.8-27B | off |
| `cleanup` (dictation) | Qwen3.5-2B | Qwen3.5-2B | off |
| `summary` (daily summaries, SEEN fallback) | talk model | talk model | off |
| `agent` (Phase 6 tool loop) | Qwen3.5-9B | Qwen3.8-27B | low/medium reasoning |
| `stt` | parakeet-tdt-0.6b-v2 (English) | same | n/a |
| `tts` | Kokoro-82M, voice `af_heart` | same | n/a |

### 3.2 Model facts to encode in profiles

- Both Qwen3.5-9B and Qwen3.8-27B take images natively (vision encoder built in). Context: 262,144 tokens natively; use 16K to 32K locally.
- Thinking is **on by default** for both. Disable with `chat_template_kwargs: {"enable_thinking": false}`. Qwen3.5 does not support `/think` or `/nothink` switches. Qwen3.8 also accepts `reasoning_effort` of `xhigh` (default), `medium` or `low`.
- Recommended non-thinking sampling (from the model cards): temperature 0.7, top_p 0.8, top_k 20, min_p 0, presence_penalty 1.5. **Override presence_penalty to 0 for `scene3d` and `cleanup`** (a presence penalty corrupts JSON and repeated words). Measure 1.5 vs 0.5 for `talk` in the Phase 2 eval, since tags repeat tokens.
- Qwen3.8-27B includes multi-token prediction (MTP). In llama.cpp it can be used for speculative decoding (`--spec-type draft-mtp` in current builds; check `llama-server --help`).
- **Coordinate format is not documented** in either model card. Qwen3-VL used a normalized 0 to 1000 grid. Phase 0 determines the native format empirically (Section 10.3).

### 3.3 Where to get weights

- Prefer official `Qwen/...` repos. For GGUF, use established quantizers (bartowski, unsloth, ggml-org, lmstudio-community). Note that different publishers' "Q4_K_M" files differ in size and quality.
- For MLX, convert from the official repo if there is no trusted conversion: `mlx_vlm.convert --hf-path Qwen/Qwen3.5-9B -q --q-bits 4` (check current flags).

---

## 4. Architecture

```
┌──────────────────────────── Clack.app (Swift) ─────────────────────────────┐
│ Hotkeys (CGEventTap)   Mic (AVAudioEngine)   ScreenCaptureKit   Mouse trail   │
│ Accessibility (AX snapshot, focused element, text insertion, AX actions)      │
│ Overlay panels: buddy cursor (SwiftUI), drawings (WKWebView + rough.js),      │
│   captions, cards, 3D panel (WKWebView + Three.js), text box, Home window     │
│ Input synth (Phase 6 drive mode)                                               │
└───────────────┬───────────────────────────────────────────────────────────────┘
                │ WebSocket ws://127.0.0.1:<port>/ws  (JSON + binary audio)
┌───────────────▼──────────────── brain (Python) ───────────────────────────────┐
│ TurnOrchestrator: STT ─► context builder ─► Engine ─► tag parser ─► TTS        │
│ vision utils (resize, crop, coords, AX snap)   memory store   scene3d          │
│ dictation (vocab, cleanup, guards)   agents + scheduler (Phase 6)              │
│ Engine interface:  MLXEngine (in-process)  |  OpenAICompatEngine (HTTP)        │
└───────────────┬───────────────────────────────────────────────────────────────┘
                │ only for OpenAICompatEngine
┌───────────────▼───────────────┐
│ llama-server / LM Studio /    │
│ Ollama (OpenAI-compatible)    │
└───────────────────────────────┘
```

### 4.1 Responsibilities

**Shell (Swift).** Owns everything that needs macOS permissions or native UI: hotkeys, mic capture, screen capture, Accessibility, overlay rendering, text insertion, synthetic input. It contains no model logic.

**Brain (Python).** Owns all model logic and state: speech-to-text, prompt building, LLM calls, streaming tag parsing, text-to-speech **and audio playback** (playback lives in the brain so it can emit exact `speech.sentence_start` events), memory, 3D scene generation, dictation cleanup, agents.

**Engine.** Runs the LLM. There are two implementations behind one interface (Section 7.3). The default is chosen in Phase 0.

### 4.2 Why this split

- The Python ML ecosystem on Apple Silicon (mlx, mlx-vlm, parakeet-mlx, mlx-audio) is where the local models run.
- macOS permissions (Screen Recording, Accessibility, Input Monitoring, Microphone) attach to the signed app, so capture and input stay in Swift.
- Pure logic (parser, coordinate math, snapping, guards) lives in Python, where it is easy to unit test.
- A future Windows shell could speak the same WebSocket protocol.

### 4.3 Reusing open-source Clicky

`github.com/farzaa/clicky` is MIT licensed (Swift, macOS 14.2+). Its menu bar app, transparent overlay `NSPanel`, buddy cursor animation, ScreenCaptureKit capture and Control+Option push-to-talk are a good reference or starting point for the shell. Drop its Cloudflare Worker and all cloud clients (Claude, AssemblyAI, ElevenLabs). If you copy code, keep the MIT copyright notice in `LICENSES/clicky-MIT.txt` and in the copied files' headers.

### 4.4 Process lifecycle

- **Production:** the shell launches the brain with `uv run --project <bundle>/brain clack-brain --port 0 --token <random>`. The brain prints `READY port=<n>` as its first stdout line. The shell connects with the token in the `Authorization` header. If the brain dies, the shell restarts it at most 3 times per minute and shows an error state on the buddy.
- **Development:** set `CLACK_BRAIN_URL=ws://127.0.0.1:8765/ws` and `CLACK_BRAIN_TOKEN=dev` so the shell connects to a brain you run yourself in a terminal (hot reload).
- **Runtime (only for OpenAICompatEngine):** `runtime.mode = "external"` (the user runs llama-server or LM Studio) or `"managed"` (the brain starts `llama-server` with the profile's arguments and stops it on exit).

---

## 5. Repo layout

```
clack/
  README.md
  docs/
    BUILD.md                      # this document
    reports/phase-N.md
  LICENSES/clicky-MIT.txt
  protocol/
    fixtures/*.json               # sample messages decoded by both Swift and Python tests
  shell/                          # Xcode project "Clack", deployment target macOS 14.2
    Clack/App/                 # AppDelegate, MenuBarController, Permissions, Onboarding
    Clack/Hotkeys/             # EventTap.swift, ChordStateMachine.swift
    Clack/Capture/             # ScreenCapture.swift (SCK), DisplayMap.swift
    Clack/Audio/               # MicCapture.swift (16 kHz mono PCM16)
    Clack/AX/                  # AXSnapshot.swift, FocusedElement.swift, TextInserter.swift, EditWatcher.swift
    Clack/Overlay/             # OverlayPanel, BuddyCursorView, DrawLayer, CaptionView, CardPanel, Scene3DPanel, TextBoxPanel
    Clack/Bridge/              # BrainClient.swift (URLSessionWebSocketTask), Messages.swift (Codable)
    Clack/Control/             # Phase 6: InputSynth.swift, DriveSession.swift
    Clack/Home/                # Phase 5: HomeWindow, SettingsView
    Clack/Resources/web/       # overlay.html, rough.min.js, scene3d.html, three.module.min.js, OrbitControls.js
    ClackTests/
  brain/
    pyproject.toml                # uv-managed, Python 3.12
    clack_brain/
      __main__.py  server.py  protocol.py  settings.py
      turn.py                     # TurnOrchestrator
      stt/       base.py parakeet.py
      tts/       base.py kokoro.py player.py chunker.py
      llm/       engine.py mlx_engine.py openai_compat.py profiles.py
      prompt/    system_prompt.md cleanup_prompt.md scene_prompt.md builder.py
      parse/     tags.py
      vision/    images.py coords.py snap.py strokes.py
      scene3d/   schema.json generate.py validate.py
      dictation/ cleanup.py vocab.py guards.py
      memory/    store.py summarize.py
      agents/    loop.py permissions.py scheduler.py tools/   # Phase 6
    tests/
  bench/
    ttft.py  coords_calibration.py  pointing_eval.py  make_pointing_set.py
    stt_tts_bench.py  scene_eval.py  dictation_eval.py
    fixtures/  results/
  config/
    models.toml
    settings.example.toml
```

Python dependencies: `fastapi`, `uvicorn[standard]`, `pydantic>=2`, `numpy`, `pillow`, `rapidfuzz`, `json-repair`, `sounddevice`, `mlx`, `mlx-lm`, `mlx-vlm`, `parakeet-mlx`, `mlx-audio`, `openai` (as an OpenAI-compatible client), `psutil`, `pytest`, `pytest-asyncio`. Phase 6 adds `apscheduler` and `mcp`.

Swift: no third-party dependencies. JS libraries (rough.js, Three.js, OrbitControls) are vendored in `Resources/web/`. **No CDN loads**: the app must work offline.

---

## 6. Shell to Brain protocol

### 6.1 Transport

- One WebSocket at `ws://127.0.0.1:<port>/ws`, header `Authorization: Bearer <token>`. Bind to 127.0.0.1 only.
- **Text frames:** JSON objects with `"type"` and, where relevant, `"turn_id"` (UUID string). Images are base64 JPEG inside JSON (localhost, a few MB is fine).
- **Binary frames:** microphone audio only: raw PCM16 little-endian, 16 kHz, mono, 20 ms per frame (640 bytes). Audio belongs to the currently open turn.
- Source of truth for message shapes: pydantic models in `brain/clack_brain/protocol.py`. Mirror them as Codable structs in `shell/Clack/Bridge/Messages.swift`. Every message type has a fixture in `protocol/fixtures/` that both test suites decode.

### 6.2 Coordinate convention on the wire

All screen geometry on the wire is in **display-local points with a top-left origin**, together with a `display_id` (`CGDirectDisplayID`). The shell converts to and from global Quartz and AppKit coordinates (Section 10.1).

### 6.3 Shell to Brain messages

| type | fields | when |
|---|---|---|
| `hello` | `shell_version`, `displays: [{id, frame_global:[x,y,w,h], scale}]`, `permissions: {screen, mic, ax, input_monitoring}` | on connect |
| `turn.begin` | `turn_id`, `mode: "talk"\|"dictate"\|"type"\|"part_click"`, `frontmost_app: {bundle_id, name, pid}`, `window_title`, `display: {id, size_pt:[w,h], scale}`, `focused_element: {role, is_secure, app_bundle_id, caret_rect_pt?}` | chord down / text box opened / 3D part clicked |
| `turn.screenshot` | `turn_id`, `full: {jpeg_b64, w_px, h_px}` (native Retina pixels, own windows excluded) | as soon as captured (talk/type modes) |
| `turn.ax_snapshot` | `turn_id`, `elements: [{id, role, subrole, title, description, value, help, frame:[x,y,w,h], enabled}]` (max 400, visible only) | within 150 ms budget, may be empty |
| `turn.stroke` | `turn_id`, `points: [[x,y,t_ms]]`, `kind: "point"\|"circle"\|"scribble"`, `bbox:[x1,y1,x2,y2]` | when the stroke is finalized (pause > 300 ms or turn end) |
| `turn.text` | `turn_id`, `text` | typed question submitted |
| `turn.end` | `turn_id`, `reason: "released"\|"cancelled"\|"submitted"` | chord up / Esc / Enter |
| `ui.part_clicked` | `turn_id`, `scene_id`, `part_id` | 3D part click (paired with `turn.begin` mode `part_click`) |
| `ui.scene_closed` | `scene_id` | 3D panel closed |
| `ui.card_closed` | `card_id` | |
| `interrupt` | `reason: "escape"\|"new_turn"` | Esc while speaking, or new chord while speaking |
| `dictation.inserted` | `turn_id`, `text`, `method: "ax"\|"paste"`, `element_ref` | after insertion |
| `dictation.edit_observed` | `turn_id`, `inserted`, `now` | edit watcher saw the inserted span change (Section 15.6) |
| `insert.result` | `turn_id`, `ok`, `method`, `error?` | after a `[TYPE]` draft insertion |
| `settings.changed` | `key`, `value` | Home window edits |
| `permission.response` | `request_id`, `decision: "once"\|"always"\|"deny"` | Phase 6 |

### 6.4 Brain to Shell messages

| type | fields | shell action |
|---|---|---|
| `hello.ack` | `brain_version`, `profile`, `models_loaded`, `engine` | show status |
| `status` | `state: "idle"\|"listening"\|"thinking"\|"speaking"\|"loading"\|"error"`, `detail?` | buddy cursor state |
| `stt.partial` | `turn_id`, `text` | live transcript bubble (dictation and talk) |
| `stt.final` | `turn_id`, `text` | |
| `assistant.sentence` | `turn_id`, `idx`, `text` | queue caption for sentence `idx` |
| `speech.sentence_start` | `turn_id`, `idx` | show caption `idx`, release overlay items queued for `idx` |
| `speech.done` | `turn_id` | start clear timer (1.5 s), buddy returns to cursor |
| `overlay.point` | `turn_id`, `idx`, `display_id`, `x`, `y`, `label`, `snapped: bool` | queue; on release fly the buddy there |
| `overlay.draw` | `turn_id`, `idx`, `display_id`, `shape: {kind: "circle"\|"arrow"\|"highlight"\|"underline"\|"box"\|"badge", ...geometry}`, `label?` | queue; on release draw |
| `overlay.clear` | `turn_id?` | clear drawings |
| `card.show` | `turn_id`, `idx`, `card_id`, `title`, `body`, `anchor?: {display_id,x,y}` | show card panel |
| `scene.show` | `scene_id`, `scene` (validated JSON, Section 14) | open 3D panel |
| `scene.focus` | `scene_id`, `part_id` | highlight + frame part |
| `insert.text` | `turn_id`, `text`, `purpose: "dictation"\|"draft"` | insert into the focused element captured at `turn.begin` |
| `error` | `code`, `message`, `turn_id?` | toast + buddy error state |
| `permission.request` | `request_id`, `title`, `detail`, `allow_always: bool` | Phase 6 prompt (also answerable by voice) |
| `drive.*` | Phase 6 (Section 17) | |

**Overlay timing rule.** Items with `idx` wait until `speech.sentence_start` for that `idx`. If text-to-speech is disabled, the brain sends `speech.sentence_start` as soon as each sentence is ready. Highlights fade after 2 s; other shapes stay until 1.5 s after `speech.done`, or until the next turn starts.

---

## 7. Talk turn lifecycle and the latency strategy

### 7.1 Sequence

```
t0  Chord down (Control+Option)
    shell: start mic immediately (keep a 300 ms pre-roll ring buffer), status=listening
    shell: capture screenshot of display under cursor (SCK, own windows excluded)  ─┐ parallel
    shell: AX snapshot of frontmost window (150 ms budget)                          ─┤
    shell: start mouse-trail tracking                                               ─┘
    shell → brain: turn.begin, then turn.screenshot, turn.ax_snapshot, audio frames
    brain: interrupt anything playing; start streaming STT
    brain: on screenshot: make the model image (Section 10.2), build L3 prefix,
           engine.extend(L3 prefix)   ← WARM-UP: prefill happens while the user is still talking
t1  Chord up
    shell → brain: turn.stroke (if any), turn.end
    brain: STT finalize → transcript (target < 250 ms)
           if transcript is empty or under 2 words AND no stroke: cancel quietly
           if stroke: extend with crop image + stroke text (Section 12)
           engine.generate(transcript fragment) → token stream
           token stream → TagParser → sentences → TTS chunker → Kokoro → player
                                    → tags → coord convert → AX snap → overlay.* (with idx)
t2  First audio plays (target: t2 - t1 ≤ 1.5 s, Section 20.3)
t3  Generation ends: handle SEEN/REMEMBER, append text-only turn to history, update snapshot,
    write metrics line
```

### 7.2 Prompt layers (built for prefix caching)

The prompt is built in three layers so that each turn only processes new tokens:

- **L1 static (constant for the whole conversation):** system prompt + PROFILE.md + VOLATILE.md + the last 2 daily summaries + coordinate spec. Memory edits made during a conversation take effect in the next conversation.
- **L2 history (append-only within a conversation):** prior turns as **text only**: user transcript, assistant reply with tags stripped, and the `[SEEN]` line. Earlier screenshots are never re-sent; their SEEN summaries stand in for them.
- **L3 turn:** a screen metadata line, the screenshot image, an optional crop image plus stroke text, an optional open-3D-scene part list, and finally the transcript.

A new conversation starts after 10 minutes idle (`conversation.idle_reset_min`), on a "new chat" command, or when L2 exceeds its token budget. When L2 overflows, drop the oldest turns.

Token budget for a 16K context: L1 ≤ 2,000, L2 ≤ 6,000, L3 images ≤ 2,500, response ≤ 800.

### 7.3 Engine interface

```python
class Engine(Protocol):
    name: str
    supports_staged_prefill: bool
    supports_json_schema: bool

    async def open_conversation(self, l1: list[ChatMessage]) -> ConvHandle: ...
    async def extend(self, conv: ConvHandle, fragment: Fragment) -> None:
        """Prefill more prompt content without generating. No-op buffering if unsupported."""
    async def mark(self, conv: ConvHandle) -> MarkId:
        """Snapshot the current state (end of L2) for cheap rollback."""
    async def rollback(self, conv: ConvHandle, mark: MarkId) -> None: ...
    def generate(self, conv: ConvHandle, final: Fragment, params: GenParams) -> AsyncIterator[str]: ...
    async def cancel(self, conv: ConvHandle) -> None: ...
    async def complete(self, messages: list[ChatMessage], params: GenParams,
                       json_schema: dict | None = None) -> str:
        """Stateless one-shot call (cleanup, scene3d, summaries)."""
```

**Per-turn flow:** `rollback(mark_end_of_L2)`, then `extend(previous turn as text)`, then `mark()`, then `extend(L3 without transcript)` during speech, then `generate(transcript)`.

### 7.4 Why two engines (important)

Qwen3.5 and Qwen3.8 use a **hybrid architecture** (Gated DeltaNet linear-attention layers plus a few full-attention layers). That part of their state is recurrent, so it cannot be rolled back to an arbitrary token position. llama.cpp's server has repeatedly reported "forcing full prompt re-processing" on every turn for these models (for example llama.cpp issue #22384 for Qwen3.5/3.6-27B). It relies on context checkpoints to cope, and the flags and behavior change between builds. Re-processing a 3,000 to 5,000 token prompt with an image every turn is far too slow for voice.

A second problem: the warm-up request must be an exact **token prefix** of the final request. With the chat-completions API, a warm-up request ends with the template's closing and generation tokens, so it is never a prefix of the final request. The server has to roll back, which the hybrid state cannot do.

- **MLXEngine (in-process, preferred if Phase 0 proves it works).** The brain loads the model with `mlx-vlm` and owns the cache objects. It does a "token-diff prefill": it keeps the list of tokens already processed, renders the full prompt with the chat template, finds the common prefix, and feeds only the new tokens. `mark()` deep-copies the cache (recurrent states are small and fixed in size; KV exists only for the full-attention layers). The warm prefix ends right after the last image's `<|vision_end|>` special token. Special tokens give a stable tokenization boundary. To get the warm prefix, render the final-style prompt with a sentinel transcript and cut at the sentinel.
  - **Hard part:** Qwen VL models use M-RoPE (multi-axis position ids for image tokens). For staged prefill, compute position ids over the whole sequence so far and slice off the new part, mirroring `get_rope_index` in mlx-vlm's `qwen3_5` implementation. Run the vision tower during `extend` for the images in that fragment.
  - **Time-box: 2 days in Phase 0.** If it fails, fall back to: (a) warm only L1+L2 (text) with MLXEngine and prefill the image on release, or (b) OpenAICompatEngine.
- **OpenAICompatEngine (simple, swappable).** Calls any `/v1/chat/completions` server. `extend`/`mark`/`rollback` only buffer messages; whether the server reuses its cache is up to the server. For llama-server, try the checkpoint flags reported in `llama-server --help` (`--ctx-checkpoints`, checkpoint interval options, `--cache-ram`) and check the logs for "forcing full prompt re-processing". Supports `response_format` JSON schema on llama-server.

`complete()` works on both engines. On MLXEngine without grammar support, JSON outputs use prompt + `json_repair` + pydantic validation + one repair round.

### 7.5 Cancellation and barge-in

A new chord press or Esc while speaking or generating sends `interrupt`. The brain then (1) stops playback within 50 ms and flushes the audio queue, (2) cancels generation (MLX: a cancel flag checked every token; HTTP: close the stream), (3) sends `overlay.clear`, (4) keeps the partial assistant text in history with the marker "(interrupted)".

---

## 8. Prompting

### 8.1 Request layout (OpenAI-style messages)

```json
[
  {"role": "system", "content": "<L1: system prompt with {COORD_SPEC}, {PROFILE}, {VOLATILE}, {DAILY} filled>"},
  {"role": "user", "content": "<previous turn transcript>"},
  {"role": "assistant", "content": "<previous reply, tags stripped> [SEEN:...]"},
  {"role": "user", "content": [
    {"type": "text", "text": "[screen] App: System Settings | Window: Wi-Fi | Image 1 is 1280x832 | 17:03"},
    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}},
    {"type": "text", "text": "[user circled] region 410,220,690,300 in image 1. Image 2 is a zoomed view of it."},
    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}},
    {"type": "text", "text": "[3D model open] V8 engine. Parts: crankshaft (Crankshaft), piston_1 (Piston 1), ..."},
    {"type": "text", "text": "[user said] how do I forget this network?"}
  ]}
]
```

The stroke and 3D parts appear only when relevant. For the warm prefix, everything up to and including the last image is warmed during speech; the 3D line and the transcript come after.

### 8.2 System prompt (`prompt/system_prompt.md`)

```
You are Clack, a friendly expert who sits next to the user's cursor on their Mac.
Each turn you get a screenshot of the display the user is looking at (image 1), and
sometimes a zoomed view of an area they circled (image 2). Your reply is spoken aloud.

How to talk:
- Talk like a helpful person sitting beside them. Short, plain sentences.
- Default to 1 to 4 sentences. Go longer only if they ask for depth.
- No markdown, lists, code blocks, emoji or URLs. Never use em dashes.
- Be concrete about what is on screen, for example "the blue Export button at the top right".

Showing things on screen:
- When you mention a specific visible thing, put a tag right before the words about it.
  Tags are invisible to the user. Never read tags out or talk about them.
- Coordinates: {COORD_SPEC}
- [POINT:x,y:label]  moves the user's buddy cursor to a spot. Use for buttons, menu items, fields.
  label is the element's visible text, or a 1 to 3 word name.
- [CIRCLE:x1,y1,x2,y2:label]  circles a region (top-left and bottom-right corners).
- [ARROW:x,y:label]  draws an arrow pointing at a spot.
- [HIGHLIGHT:x1,y1,x2,y2]  briefly highlights a region.
- [UNDERLINE:x1,y1,x2,y2]  underlines a line of text.
- [CARD:title|body]  shows a small note card. Body is at most 40 words. Use it for shortcuts,
  formulas, or anything easier to read than to hear.
- [SCENE3D:object and the parts to label]  when the answer is about a real physical object or
  structure (an engine, a molecule, an organ, a building) and a 3D model would help. Also say
  something like "I'll pull up a 3D model".
- [FOCUS3D:part_id]  highlights a part of the open 3D model.
- Use at most 4 visual tags per reply.
- Only point at things you can actually see in image 1. If you cannot find something, say so.
- Never say you are pointing, circling or showing something unless your reply has the matching tag.

Writing for the user:
- If they ask you to write, reply or draft text for the field they are typing in, put the exact
  text in [TYPE]...[/TYPE]. It is typed into their app, not spoken. Outside the block, say one
  short sentence like "Here's a draft."

Walkthroughs:
- If they want to be guided through a task, give only the next single step, point at it, and
  end with "Tell me when you're ready for the next step."

Memory:
- If they tell you something to remember about them, or a lasting preference about how you
  should talk, add [REMEMBER:profile:one short sentence]. For what they are working on right
  now, use [REMEMBER:volatile:one short sentence].
- If they ask you to forget something, add [FORGET:profile:the thing] or [FORGET:volatile:the thing].
- End every reply with [SEEN:one sentence about what is on screen and what they were doing].
  This is a private note and is never spoken.

About the user:
{PROFILE}

What they are working on:
{VOLATILE}

Recent days:
{DAILY}
```

Phase 6 adds: "If they ask you to do a multi-step task on their computer (create, organize, research, schedule), reply in one sentence and add [AGENT:clear task description]."

### 8.3 `{COORD_SPEC}` variants (picked from the model profile)

- `norm1000`: "x and y are integers from 0 to 1000, relative to image 1. (0,0) is the top-left corner and (1000,1000) is the bottom-right corner."
- `image_px`: "x and y are pixel positions in image 1, which is {W}x{H} pixels. (0,0) is the top-left corner."
- `norm1`: "x and y are decimals from 0.0 to 1.0 with three digits, relative to image 1. (0,0) is the top-left corner."

For `image_px`, include `{W}x{H}` in L1 only if it is constant for the conversation (same display). If the display changes, start a new conversation.

### 8.4 Tag grammar (formal)

```
tag        := "[" NAME ":" args "]" | "[TYPE]" text "[/TYPE]"
NAME       := POINT | CIRCLE | ARROW | HIGHLIGHT | UNDERLINE | CARD | SCENE3D | FOCUS3D
              | REMEMBER | FORGET | SEEN | AGENT
POINT      := num "," num ":" label
CIRCLE     := num "," num "," num "," num ":" label
ARROW      := num "," num ":" label
HIGHLIGHT  := num "," num "," num "," num
UNDERLINE  := num "," num "," num "," num
CARD       := title "|" body            (body may contain ":" and ",")
SCENE3D    := free text
FOCUS3D    := part_id
REMEMBER   := ("profile" | "volatile") ":" free text
FORGET     := ("profile" | "volatile") ":" free text
SEEN       := free text
AGENT      := free text
num        := optional "-", digits, optional "." digits
```

Be lenient: allow spaces around separators, accept a missing label, and accept `x y` with a space instead of a comma. If a numeric tag has fewer numbers than required, drop it and log `tag_malformed`.

---

## 9. Streaming tag parser and speech pipeline

### 9.1 TagParser (`parse/tags.py`, pure, unit tested)

Input: text chunks from the engine. Output: an ordered stream of events: `Text(str)`, `Tag(name, args, raw)`, `TypeBlock(text)`.

States: `TEXT`, `BRACKET` (saw `[`, buffering), `TYPE_BLOCK` (inside `[TYPE]` until `[/TYPE]`).

- In `TEXT`, on `[`, switch to `BRACKET` and buffer.
- In `BRACKET`: if the buffer matches `^\[(POINT|CIRCLE|...|AGENT):[^\]\n]*\]$`, emit a `Tag`. If it equals `[TYPE]`, switch to `TYPE_BLOCK`. If a `]` arrives without matching, or the buffer exceeds 600 chars, or a newline arrives before `]`, flush the buffer as literal `Text`.
- `TYPE_BLOCK` accumulates until `[/TYPE]`, then emits `TypeBlock`. If the stream ends inside the block, emit what was collected.
- Strip any `<think>...</think>` defensively (thinking should be off).
- Text sanitizer for speech: remove markdown symbols (`*`, `#`, backticks, leading `- `), replace URLs with "the link", collapse whitespace, and replace any em dash with ", ".

### 9.2 Sentence chunker (`tts/chunker.py`, pure)

- **First chunk:** emit as soon as there are at least 4 words and a `, . ; : ! ?` boundary, or at 12 words, whichever comes first. This minimizes time to first audio.
- **Later chunks:** cut at sentence boundaries (`. ! ?` followed by a space or the end), or at 30 words.
- Do not split inside numbers like "3.5" or abbreviations ("e.g.", "Mr.", "macOS 14.2").
- Each chunk gets an incrementing `idx` and is sent as `assistant.sentence`.
- **Tag timing:** a `Tag` event takes the `idx` of the chunk that contains the next text. A tag after all text attaches to the last chunk. A tag before any text gets `idx` 0.

### 9.3 Tag handling in TurnOrchestrator

| Tag | Action |
|---|---|
| POINT, ARROW | convert coords (Section 10), AX snap (Section 11), emit `overlay.point` / `overlay.draw{arrow}` |
| CIRCLE, HIGHLIGHT, UNDERLINE | convert box, optional snap to the containing element for CIRCLE, emit `overlay.draw` |
| CARD | `card.show` (anchor = the last POINT in this turn, if any) |
| SCENE3D | start scene generation as a background task (Section 14); does not block speech |
| FOCUS3D | `scene.focus` if the part exists in the open scene; otherwise ignore |
| TYPE block | `insert.text{purpose:"draft"}` into the element focused at `turn.begin`; never spoken |
| REMEMBER | memory append with dedupe (Section 16) |
| FORGET | remove the best-matching memory line (Section 16) |
| SEEN | store as this turn's screen summary; never spoken |
| AGENT | Phase 6: create a job |

### 9.4 Text-to-speech and playback

- `tts/kokoro.py`: Kokoro-82M through mlx-audio, loaded once at startup. Voice from settings (default `af_heart`), speed 1.0.
- Pipeline: chunk queue → synth worker (synthesize chunk k+1 while k plays) → player (`sounddevice` OutputStream, 24 kHz). On the first sample of chunk k, send `speech.sentence_start{idx:k}`. When the queue empties and generation has finished, send `speech.done`.
- Interrupt: stop the stream, clear the queues, cancel the synth task.
- If TTS is disabled in settings (captions only), skip synthesis and emit `speech.sentence_start` as chunks arrive, with a reading-time delay of 60 ms per word between them.

### 9.5 Speech-to-text

- `stt/parakeet.py`: `parakeet-mlx` with `mlx-community/parakeet-tdt-0.6b-v2` (English, outputs punctuation and capitalization). Use its streaming API (`transcribe_stream`) and feed 20 ms frames. Emit `stt.partial` at most every 150 ms; finalize on `turn.end`.
- **Near-silence guard:** compute RMS per frame. If speech frames (RMS above an adaptive threshold) total under 250 ms, treat the turn as empty and drop it.
- `stt/base.py` defines the interface, so a multilingual model can be added later.

---

## 10. Screen capture and coordinates

### 10.1 Coordinate spaces

| Space | Origin | Units | Owner |
|---|---|---|---|
| M (model output) | top-left of image 1 | depends on `coord_format` | model |
| I (model image) | top-left | pixels of the image sent to the model (Wi x Hi) | brain |
| F (full capture) | top-left | native pixels (Wf x Hf, Retina 2x) | brain (in memory) |
| D (display-local) | top-left of display | points (Wd x Hd) | wire format |
| G (global Quartz) | top-left of primary display | points | shell, AX APIs, CGEvent |
| A (AppKit) | bottom-left of primary display | points | shell windows |

Conversions (`vision/coords.py` for M, I, F, D; Swift `DisplayMap` for D, G, A):

```
M→I:  norm1000: xi = xm/1000*Wi, yi = ym/1000*Hi
      norm1:    xi = xm*Wi,      yi = ym*Hi
      image_px: xi = xm,         yi = ym
I→D:  xd = xi * Wd/Wi,  yd = yi * Hd/Hi
F→D:  xd = xf * Wd/Wf,  yd = yf * Hd/Hf
D→G:  xg = display.frame_global.x + xd,  yg = display.frame_global.y + yd
G→A:  xa = xg,  ya = primaryDisplayHeight - yg
```

Clamp every result to its display bounds. Boxes convert corner by corner, then normalize so that x1<x2 and y1<y2. For the crop image (Section 12), map I_crop → F using the crop origin and scale, then F → D.

### 10.2 Capture and the model image

- Shell: `SCScreenshotManager.captureImage` with an `SCContentFilter` for the display under the cursor that **excludes all of Clack's own windows** (overlay, cards, 3D panel, text box), so drawings never show up in what the model sees. Capture at native resolution and encode as JPEG quality 85 for `turn.screenshot.full`.
- Brain (`vision/images.py`): build the model image from F:
  - scale so the longest side is `max_image_side` (default 1280; **[DECIDE IN PHASE 0]**: 1024 vs 1280 vs 1536 for the accuracy/latency trade-off), keeping the aspect ratio
  - round each side to a multiple of `image_multiple` (32) so the model's image processor does not resize again behind our back. Example: a 1512x982 pt display becomes 1280x832.
  - JPEG quality 85
- Keep F in memory for crops and zoom refine until the turn ends, then drop it.
- Screen metadata line: app name, window title, image size, local time.

### 10.3 Determining the coordinate format (Phase 0)

`bench/coords_calibration.py`:

1. Generate 30 synthetic UI images with Pillow at 1280x832: 10 to 14 labeled buttons each (random positions, sizes, colors, realistic font), plus distractor text. Ground truth = button centers.
2. Prompt A (no format given): "Point at the button labeled '{label}'. Reply only with [POINT:x,y:label]." Parse x,y, then score the error against ground truth under each hypothesis (`norm1000`, `norm1`, `image_px`). The native format is the one with the lowest median error.
3. Prompt B: state the winning format explicitly, using the `{COORD_SPEC}` wording, and confirm the error does not get worse.
4. Repeat with real screenshots from `bench/fixtures/pointing/` (Section 20.4).
5. Write `coord_format` and the median pixel error into `config/models.toml` and the Phase 0 report.

---

## 11. Pointing accuracy

A local 9B will point less precisely than frontier models. Three layers compensate.

### 11.1 AX snapshot (shell)

At `turn.begin`, walk the frontmost app's focused window (and the menu bar if open) with the Accessibility API:

- Max depth 30, max 400 elements, 150 ms budget. Skip invisible or offscreen elements and those with zero-size frames.
- Keep roles that matter: buttons, menu items, checkboxes, radio buttons, pop-ups, text fields, tabs, links, rows/cells with titles, images with descriptions, static text under 60 chars.
- Frames are converted to display-local points (D).
- **Electron apps** expose a sparse tree unless asked. Set the `AXManualAccessibility` attribute to true on the app's AXApplication element once per app launch.

### 11.2 Snap (brain, `vision/snap.py`, pure)

Input: the model point p (D space), the model label, AX elements. Output: the snapped point and `snapped: bool`.

```
candidates = elements whose frame contains p, or whose center is within R = 80 pt of p
exclude elements with area > 15% of the display (containers)
for each candidate:
    text   = join(title, description, value, help)
    s_lab  = rapidfuzz.fuzz.WRatio(label, text) / 100       (0 if either is empty)
    s_dist = 1 - min(dist(p, frame) / R, 1)                 (dist = 0 if p is inside the frame)
    score  = 0.65 * s_lab + 0.35 * s_dist + (0.1 if p is inside the frame else 0)
best = argmax(score)
if best.score >= 0.55: return center(best.frame), True
else:                  return p, False
```

For CIRCLE, if a single candidate covers more than 60% of the box, snap the box to that frame with 6 pt padding. Log every snap decision in debug mode for tuning. Tune the weights on the pointing eval set (Section 20.4).

### 11.3 Zoom refine (optional, always on for agent clicks)

If the point is not snapped and `pointing.zoom_refine = true` (default false in talk mode, true in Phase 6):

1. Crop 512x512 F pixels centered on p (clamped to the image).
2. Make a stateless `complete()` call: "This is a zoomed part of the screen. Point at '{label}'. Reply only with [POINT:x,y:label]." Use the same coordinate spec, relative to the crop.
3. Map the result back through crop → F → D. Accept it if it lands within 200 F px of the original guess.

The cost is one extra small vision call (~256 image tokens).

### 11.4 Optional: AX list in the prompt

Behind the flag `pointing.ax_in_prompt` (default off), add up to 60 interactive elements to L3 as compact lines (`#12 button "Export" @ 1180,44`) and allow `[POINT:#12]`. Measure on the eval: it may help the 9B a lot, at a token cost of about 800.

---

## 12. Spatial context (circling while you ask)

- While the talk chord is held, the shell records the global mouse position (NSEvent global monitor for mouse moved and dragged) as `[x, y, t]` in D space at up to 60 Hz.
- It draws a paint trail on the overlay: 4 pt stroke, accent color, fading over 2 s.
- **Finalize** the stroke on a pause of more than 300 ms or at turn end. Classify in `vision/strokes.py` (pure; mirrored in Swift only for live rendering):
  - path length < 25 pt → `point` at the last position
  - start within 40 pt of the end, and bbox wider and taller than 30 pt → `circle`, region = bbox
  - otherwise, if path length > 60 pt → `scribble`, region = bbox padded by 12 pt
  - otherwise ignore (incidental mouse movement)
- Brain on `turn.stroke`:
  - **Crop:** the region from F, padded by 20%, at least 256 px on each side, longest side ≤ 768, each side rounded to a multiple of 32. Draw a thin 2 px outline of the stroke on the crop.
  - Append to L3 after image 1: the text `[user circled] region x1,y1,x2,y2 in image 1. Image 2 is a zoomed view of it.` (coords in the model's coordinate format) followed by the crop image. For `point`: `[user pointed] at x,y in image 1.` plus a 384x384 crop.
  - Image 1 itself is never modified, so the warmed prefix stays valid. The stroke is appended as an extension.

---

## 13. Overlay UI

### 13.1 Panels

| Panel | Type | Mouse | Notes |
|---|---|---|---|
| Overlay (one per display) | borderless `NSPanel`, level `.screenSaver`, `ignoresMouseEvents = true`, `collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]`, transparent | click-through | hosts buddy cursor (SwiftUI) + drawing WKWebView + captions |
| Card | `.nonactivatingPanel`, floating | interactive | never steals focus from the user's app |
| 3D scene | `.nonactivatingPanel`, resizable, close button | interactive | WKWebView, drag to rotate |
| Text box | panel that becomes key only while typing | interactive | double-tap Control |
| Home | normal window | interactive | Phase 5 |

All Clack windows are excluded from screen capture (Section 10.2).

### 13.2 Buddy cursor

- A small accent-colored shape offset (+18, +18) pt from the real cursor, following it with a spring animation.
- States: idle (dim), listening (pulse plus a level meter driven by mic RMS), thinking (three-dot shimmer), speaking (soft glow), error (red blink twice).
- On `overlay.point`: fly along a curved Bezier path to the target (duration 0.35 to 0.7 s, scaled by distance, ease-in-out). Show a small label bubble and stay until the next point or until the clear timer runs out, then fly back to the cursor.
- Reuse the open-source Clicky overlay and animation code if helpful (MIT notice).

### 13.3 Drawings (`Resources/web/overlay.html`)

- A transparent WKWebView (`setValue(false, forKey: "drawsBackground")`) covering the display, with a canvas and **rough.js** for a hand-drawn look (roughness ~1.2, bowing ~1).
- JS API, called through `evaluateJavaScript`, with D-space coordinates:
  - `overlay.circle(x1,y1,x2,y2,label)`: ellipse padded by 10 pt
  - `overlay.arrow(x,y,label)`: arrow from a point 90 pt away (placed so it stays on screen and avoids the target box) to (x,y)
  - `overlay.highlight(x1,y1,x2,y2)`: translucent filled rect, fades after 2 s
  - `overlay.underline(x1,y1,x2,y2)`: rough line under the box
  - `overlay.box(...)`, `overlay.badge(x,y,n)` (numbered step)
  - `overlay.trail(points)`: the user's live paint trail
  - `overlay.clear()`
- Draw-on animation: stroke dash offset over 300 ms.
- Labels use a handwritten-style font bundled with the app (pick an OFL-licensed font and include its license).

### 13.4 Captions

Toggle in settings (default on). Bottom-center of the display under the cursor, at most 2 lines, current sentence only, semi-opaque pill background, fade in and out. Driven by `speech.sentence_start`. If the user closes Home or a card mid-answer, captions continue.

### 13.5 Cards

Title + body (plain text, at most 40 words, light markdown: bold and inline code only). Placed near the anchor if given (right side if space allows), otherwise top-right of the display. Auto-dismiss 20 s after `speech.done` unless hovered. Stored in conversation history.

---

## 14. 3D scenes

### 14.1 Flow

1. The talk model emits `[SCENE3D:a V8 engine with labeled pistons, crankshaft, camshafts, valves, cylinder heads]` and says something like "I'll pull up a 3D model."
2. The brain starts a background `complete()` on the `scene3d` role with `scene_prompt.md`, the JSON schema (`scene3d/schema.json`), and the description. Use a JSON-schema constraint if the engine supports it; otherwise use json_repair + validation.
3. Validate (14.3). On failure, do one repair round: send the errors back and ask for corrected JSON. If it fails again, say "I couldn't build that model" and send a card instead.
4. `scene.show` opens the 3D panel. Save the scene to `scenes/<scene_id>.json` and reference it in the conversation log.
5. While the panel is open, L3 includes `[3D model open] <title>. Parts: id (name), ...`. The list is compact; the full JSON is not resent.
6. Clicking a part sends `turn.begin{mode:"part_click"}` + `ui.part_clicked`. The brain creates a turn whose user text is `[user clicked 3D part] <name> (<id>) in "<title>". What is this part and what does it do?`, unless the talk chord is also held, in which case the spoken question replaces the default. Part-click turns include the latest screenshot only if one is less than 10 s old; otherwise they are text only.
7. The model can answer with `[FOCUS3D:part_id]` to highlight and frame a part.

### 14.2 Schema (summary; full JSON Schema in `scene3d/schema.json`)

```json
{
  "title": "V8 engine",
  "up": "y",
  "parts": [
    {
      "id": "crankshaft",
      "name": "Crankshaft",
      "description": "Turns the pistons' up and down motion into rotation.",
      "group": "bottom end",
      "shape": {"type": "cylinder", "radiusTop": 0.25, "radiusBottom": 0.25, "height": 6},
      "position": [0, -1.5, 0],
      "rotation": [0, 0, 90],
      "color": "#8a8f98",
      "material": "metal"
    }
  ],
  "annotations": [{"partId": "crankshaft", "text": "Rotates"}]
}
```

- `shape.type`: `box{width,height,depth}`, `sphere{radius}`, `cylinder{radiusTop,radiusBottom,height}`, `cone{radius,height}`, `torus{radius,tube}`, `capsule{radius,length}`, `lathe{points:[[r,y],...]}` (pistons, bottles, vases), `extrude{points:[[x,y],...],depth}` (plates, walls, brackets), `tube{path:[[x,y,z],...],radius}` (pipes, wires, chemical bonds).
- `rotation` in degrees (XYZ order). `material` one of `metal | plastic | glass | rubber | organic | stone | wood | emissive`.
- Limits: 4 to 60 parts, ids `snake_case` and unique, `description` ≤ 25 words, all numbers finite, sizes > 0.

### 14.3 Validation (`scene3d/validate.py`, pure)

Pydantic model from the schema, plus: unique ids, annotation `partId`s that exist, at most 64 points in a lathe/extrude/tube, and a bounding box computed for the camera fit. Normalize scale so the scene fits in a 10-unit cube centered at the origin.

### 14.4 Scene prompt (`prompt/scene_prompt.md`, outline)

"You design simple 3D models for a teaching app, built from basic shapes. Output only JSON matching the schema. Use 8 to 40 parts with realistic proportions, y-up, centered on the origin. Give every meaningful part a clear id and name, and a one-sentence description a student would find useful. Use realistic colors. Group related parts." Include one complete small example (a desk lamp with 6 parts) in the prompt. Use the non-thinking sampling with presence_penalty 0 and temperature 0.4.

### 14.5 Renderer (`Resources/web/scene3d.html`)

- Three.js (vendored, ES module) + OrbitControls: drag to rotate, scroll to zoom, right-drag to pan. Hemisphere light + directional light with soft shadows off by default (performance). `MeshStandardMaterial` with metalness and roughness per material, and `side: DoubleSide` for lathe and extrude shapes to avoid dark shells.
- Hover: raycast, emissive highlight, tooltip with the part name. Click: `window.webkit.messageHandlers.clack.postMessage({type:"part_clicked", partId})`.
- `scene.focus`: highlight the part (outline via emissive pulse), tween the camera to frame it over 500 ms.
- Header shows the title. Buttons: reset view, explode (move parts outward along the vector from the scene center, 40%), close.
- Fallback if WebGL2 fails: show a list of parts with descriptions.

---

## 15. Dictation

### 15.1 Hotkeys and chord state machine (`Hotkeys/ChordStateMachine.swift`)

Uses a **listen-only** CGEventTap on `flagsChanged` and `keyDown` (needs Input Monitoring).

- Chords: Talk = Control+Option. Dictate = Fn+Control (`.maskSecondaryFn` + `.maskControl`). Typed question = double-tap Control (with no other modifier). All are rebindable in settings.
- Chord settle window: 70 ms after the first modifier goes down before classifying, because both chords contain Control.
- **Hold:** start recording immediately on chord detection (pre-roll included). On release:
  - if held < 220 ms, it is a tap: discard the audio and check for a double-tap
  - otherwise, end the turn
- **Double-tap:** two taps within 350 ms. For Dictate this toggles hands-free mode: the next double-tap or a single press stops it. Auto-stop after 60 s of silence or 10 min total.
- Typing any non-modifier key while a chord is held cancels the turn (the user was using a normal shortcut).
- Esc during speaking or drive sends `interrupt` (observed, not consumed).

### 15.2 Flow

1. On chord down, the shell captures the focused element (AX `kAXFocusedUIElementAttribute` of the frontmost app): role, whether it is `AXSecureTextField`, and the caret rect (`kAXBoundsForRangeParameterizedAttribute` on the selected range). **If it is a secure field, refuse**: show a small "Not in password fields" bubble and do not record.
2. Show a live transcript bubble near the caret (fallback: near the mouse), fed by `stt.partial`.
3. On release, the brain finalizes speech-to-text, then: vocab substitution (15.6), near-silence guard, cleanup (15.3) if enabled and the text has at least 4 words, then guards (15.4), newline collapse, then `insert.text{purpose:"dictation"}`.
4. The shell inserts the text (15.5), replies with `dictation.inserted`, and starts the edit watcher.

### 15.3 Cleanup (`dictation/cleanup.py`, prompt in `prompt/cleanup_prompt.md`)

Role `cleanup` (Qwen3.5-2B), thinking off, temperature 0.2, top_p 0.8, presence_penalty 0, max_tokens = 2 × input tokens + 20, **timeout 1.2 s** (fall back to the raw text).

```
You clean up dictated text. Output only the cleaned text and nothing else.
Rules:
- Fix punctuation, capitalization and obvious speech recognition mistakes.
- Remove filler words (um, uh, "you know", and "like" when it is filler) and false starts.
- Keep the speaker's own words and meaning. Never add, answer, summarize or reword.
- Never use em dashes. Use commas or periods instead.
- Preferred spellings: {VOCAB}
- The text will be typed into: {APP_NAME}.
```

### 15.4 Guards (`dictation/guards.py`, pure)

Use the raw text instead of the cleaned output if:

- the cleaned output has more than `raw_words + 3` words, or fewer than 60% of `raw_words` after removing filler
- it starts with a wrapper ("Here is", "Sure", "Cleaned text:") or contains quotes around the whole text
- it contains a newline, an angle-bracket tag, or `[`

Always: collapse `\r` and `\n` to single spaces (so dictated text can never run as a terminal command), strip control characters, and replace em dashes with ", ".

### 15.5 Insertion (`AX/TextInserter.swift`)

1. **AX first:** if the focused element's `kAXSelectedTextAttribute` is settable, set it to the text (this inserts at the caret and replaces the selection). Verify by reading back `kAXValueAttribute`. If it worked, `method = "ax"`.
   **Exception:** skip AX in a Chromium browser's own UI (Chrome / Brave / Edge / Arc address bar, find bar), i.e. a focused field with no `AXWebArea` ancestor. Chrome's omnibox takes an AX insert without running autocomplete, so Return acts on stale suggestions and does nothing for a while. Paste goes through its normal edit path. Fields inside web pages keep using AX.
2. **Paste fallback:**
   - save all current pasteboard items (every type)
   - write the text plus the marker type `org.nspasteboard.TransientType` (so clipboard managers skip it)
   - post Cmd+V with CGEvent, using the key code that produces "v" in the **current keyboard layout** (look it up via `TISCopyCurrentKeyboardLayoutInputSource` + `UCKeyTranslate`; do not hardcode 9)
   - restore the saved pasteboard after 250 ms
   - `method = "paste"`
3. Insert into the element captured at `turn.begin`. If the frontmost app changed, insert anyway into whatever is focused now and log it.

### 15.6 Learned vocabulary (`AX/EditWatcher.swift` + `dictation/vocab.py`)

- After insertion, the shell polls the element's `kAXValueAttribute` every 750 ms for 20 s. It tracks the inserted span (start offset + text) and sends `dictation.edit_observed{inserted, now}` if the span's text changes.
- The brain diffs word tokens (`difflib.SequenceMatcher`). For each 1-to-1 word replacement where the new word is not just a case or punctuation change and is not a common English word (bundled 50k word list), it adds `{word: new, heard_as: [old]}` to `dictionary.json`.
- Use of the dictionary: (a) before cleanup, replace whole-word, case-insensitive `heard_as` matches with `word`; (b) pass the words as `{VOCAB}` to cleanup (max 100, most recently used first). Users can edit the dictionary in Home > Dictation.

### 15.7 Screen-aware drafting

Done through talk mode: hold Control+Option in an email or message field and say "reply saying I can make Thursday". The model returns `[TYPE]...[/TYPE]`, and the brain sends `insert.text{purpose:"draft"}`. Insertion uses the same path as 15.5, but newlines are allowed in drafts (paste only, never AX for multi-line text). **Exception:** if the focused app is a terminal (Terminal, iTerm2, Warp, Ghostty), collapse newlines anyway.

---

## 16. Memory

### 16.1 Files (`~/Library/Application Support/Clack/`)

```
memory/PROFILE.md          # name, language, how they like answers; "## Answer style" section
memory/VOLATILE.md         # what they're working on now; capped at 40 lines, oldest dropped
conversations/YYYY-MM-DD/<conv_id>.jsonl   # one line per turn (see 16.2)
screen_log.jsonl           # {ts, app, window_title, seen}
daily/YYYY-MM-DD.md        # ≤ 120-word summary of that day
scenes/<scene_id>.json
dictionary.json
settings.toml
metrics/turns.jsonl
```

No screenshots or audio, ever (unless `debug.save_captures`, which writes to `debug/` and shows a red dot on the buddy).

### 16.2 Turn record

```json
{"ts": "...", "turn_id": "...", "mode": "talk", "app": "Safari", "window": "...",
 "user": "how do I ...", "stroke": {"kind": "circle", "bbox": [410, 220, 690, 300]},
 "assistant": "full text with tags", "spoken": "text without tags",
 "seen": "...", "tags": [{"name": "POINT", "args": "...", "snapped": true}],
 "scene_id": null, "card_ids": [], "interrupted": false, "metrics_ref": "..."}
```

### 16.3 Writes

- `[REMEMBER:profile:...]` / `[REMEMBER:volatile:...]`: append as `- <fact>` under the right file. Dedupe with rapidfuzz ratio > 85 against existing lines (replace the older line). Profile facts about answer style go under `## Answer style`.
- Voice commands are handled by the model through tags: "remember that..." becomes REMEMBER, "forget that..." becomes `[FORGET:profile|volatile:text]`. For FORGET, the brain removes the best-matching line if its ratio > 70. (Phase 1 parses and logs these tags; Phase 4 acts on them.)
- `[SEEN:...]` goes to the turn record and `screen_log.jsonl`. If a reply is missing SEEN, skip it; do not make an extra call.
- **Daily summaries:** when the first turn of a new day arrives, or when idle for 30 min, summarize yesterday's turn records with `complete()` (role `summary`, text only) into `daily/<date>.md`. Run it in the background and never during an active turn.

### 16.4 Reads

- L1 at conversation start: PROFILE (≤ 300 tokens), VOLATILE (≤ 300), the last 2 daily summaries.
- L2: the current conversation's turns (text + SEEN), 20 turns max.
- "What was on my screen earlier?" works because SEEN lines are in L2. For earlier days, the daily summaries are in L1. A search tool over `screen_log.jsonl` comes later.

---

## 17. Agents and computer control (Phase 6)

### 17.1 Jobs

- `[AGENT:task]` from talk mode, or "agent, ..." in a typed question, creates a **job**: an asyncio task in the brain with its own conversation, working folder `~/Clack/Jobs/<job_id>/`, and status card ("Working on: ..." with a live step log, stop button, follow-up box).
- The job loop uses OpenAI-style tool calling with the `agent` role. On Balanced it shares the resident 9B and runs between talk turns; talk turns take priority, so pause the job loop while a talk turn is active. Setting `agents.quality_when_idle` (default off): if the user has been idle for 2 minutes, unload the 9B, load the 27B, run the job, then swap back.
- Limits: 40 tool calls per job, 20 min wall clock. A job that is waiting on the user stops after 20 min without an answer and can be resumed with Retry.
- Results: a final card plus a spoken one-liner if the user is not mid-turn.

### 17.2 Tools

| Tool | Tier | Notes |
|---|---|---|
| `screenshot()` | auto | current display, same pipeline as talk |
| `ax_find(query)` | auto | search the AX snapshot by text/role, returns ids + frames |
| `read_file(path)`, `list_dir(path)` | auto | only inside allowed folders (settings) |
| `write_file(path, content)` | ask | only inside allowed folders; never overwrite without "ask" |
| `applescript(script)` | ask (reads: auto) | Notes, Calendar, Reminders, Finder; run with `osascript`; 15 s timeout |
| `shell(cmd)` | ask | cwd = job folder, 60 s timeout, no `sudo`, deny list (`rm -rf /`, `curl \| sh`, ...) |
| `click(target)` | ask once per conversation | target = AX element id (preferred) or a point; Section 17.4 |
| `type_text(text)`, `key(combo)`, `scroll(dx,dy)` | ask once per conversation | |
| `web_fetch(url)` | ask (if enabled) | httpx, text extraction; off by default |
| `mcp.*` | per server setting | MCP client over stdio or HTTP, configured in settings |

Destructive or outward actions (delete files, send email or messages, submit forms, purchases, calendar invites to other people) **always ask**, with no "always allow" option.

### 17.3 Permission gate

`permission.request` shows a prompt panel with **Allow once / Always allow (this conversation) / Not now**, also answerable by voice (hold the talk chord and say "yes", "allow", "always", "no"). Declined requests stay declined for 30 minutes for the same tool + target. Answering does not count as a talk turn.

### 17.4 Drive mode

- **Prefer AX actions:** `AXUIElementPerformAction(kAXPressAction)` and setting `kAXValueAttribute` work without moving the user's cursor.
- **Fallback:** CGEvent mouse and keyboard events. The buddy cursor visibly leads each action.
- Mark all synthetic events with `eventSourceUserData = 0x51DE` so the event tap can tell them apart.
- **Kill switch (instant):** Esc, any physical mouse movement over 5 pt (events without the marker), or pressing the talk chord. Stop, release any held keys and buttons, and say "Okay, you've got it."
- Before every click: zoom refine (Section 11.3) if not AX-targeted.

### 17.5 Routines

- "Every Tuesday and Thursday at 5, summarize my reminders" becomes a `complete()` call with a JSON schema `{cron, task, title}`. Confirm by voice ("I'll do that every Tuesday and Thursday at 5. Okay?").
- Store in `routines.json` and schedule with APScheduler while the app is running. A missed run catches up once after wake.
- Pause after 3 consecutive failures; offline failures do not count.
- Manage routines in Home > Routines.

### 17.6 Personas (Phase 6b, optional)

Named personas, each with its own `memory/`, `conversations/` and job folder under `personas/<slug>/`. Switch by voice ("talk to Inbox Hunter") or in Home.

---

## 18. Configuration

### 18.1 `config/models.toml`

```toml
[profiles.balanced]
talk = "qwen3_5_9b"
scene3d = "qwen3_5_9b"
cleanup = "qwen3_5_2b"
summary = "qwen3_5_9b"
agent = "qwen3_5_9b"

[profiles.quality]
talk = "qwen3_8_27b"
scene3d = "qwen3_8_27b"
cleanup = "qwen3_5_2b"
summary = "qwen3_8_27b"
agent = "qwen3_8_27b"

[models.qwen3_5_9b]
engine = "mlx"                       # "mlx" | "openai_compat"   [DECIDE IN PHASE 0]
path = "~/models/Qwen3.5-9B-mlx-4bit"
# for openai_compat instead:
# base_url = "http://127.0.0.1:8080/v1"
# model_name = "qwen3.5-9b"
vision = true
coord_format = "auto"                # set by coords_calibration: norm1000 | norm1 | image_px
image_multiple = 32
max_image_side = 1280                # [DECIDE IN PHASE 0]
context = 16384
disable_thinking = { chat_template_kwargs = { enable_thinking = false } }
sampling = { temperature = 0.7, top_p = 0.8, top_k = 20, min_p = 0.0, presence_penalty = 1.5 }
supports_json_schema = false

[models.qwen3_5_2b]
engine = "mlx"
path = "~/models/Qwen3.5-2B-mlx-4bit"
vision = false                       # text use only for cleanup
context = 4096
disable_thinking = { chat_template_kwargs = { enable_thinking = false } }
sampling = { temperature = 0.2, top_p = 0.8, top_k = 20, presence_penalty = 0.0 }

[models.qwen3_8_27b]
engine = "openai_compat"             # or mlx if a 3-bit MLX build fits; [DECIDE IN PHASE 0]
base_url = "http://127.0.0.1:8080/v1"
model_name = "qwen3.8-27b"
managed_cmd = "llama-server -m ~/models/Qwen3.8-27B-IQ3_M.gguf --mmproj ~/models/mmproj-Qwen3.8-27B-F16.gguf -ngl 99 -c 16384 -fa on --jinja --cache-type-k q8_0 --port 8080"
vision = true
coord_format = "auto"
image_multiple = 32
max_image_side = 1280
context = 16384
disable_thinking = { chat_template_kwargs = { enable_thinking = false } }
sampling = { temperature = 0.7, top_p = 0.8, top_k = 20, presence_penalty = 1.5 }
supports_json_schema = true
```

The cleanup 2B and the talk 9B are separate MLX models in the same brain process. Load both at startup on Balanced.

### 18.2 `settings.toml` (defaults)

```toml
profile = "balanced"
[hotkeys]
talk = "ctrl+option"
dictate = "fn+ctrl"
typed = "ctrl ctrl"          # double-tap
home = "ctrl+cmd+a"
[voice]
tts_enabled = true
voice = "af_heart"
speed = 1.0
captions = true
[dictation]
cleanup = true
language = "en"
[pointing]
zoom_refine = false
ax_in_prompt = false
[conversation]
idle_reset_min = 10
history_turns = 20
[agents]
enabled = false
quality_when_idle = false
allowed_folders = ["~/Clack"]
web_fetch = false
[debug]
save_captures = false
log_level = "info"
```

---

## 19. Permissions, onboarding and macOS gotchas

### 19.1 Permissions

| Permission | Why | Check |
|---|---|---|
| Microphone | push-to-talk, dictation | `AVCaptureDevice.authorizationStatus(for: .audio)` |
| Screen Recording | screenshots via ScreenCaptureKit | `CGPreflightScreenCaptureAccess()` |
| Accessibility | AX snapshot, focused element, insertion, AX actions, posting events | `AXIsProcessTrusted()` |
| Input Monitoring | listen-only event tap for hotkeys | `IOHIDCheckAccess(kIOHIDRequestTypeListenEvent)` |

**Onboarding** (first launch): a short guided flow in the spirit of HeyClicky's tutorial. Grant each permission (deep-link to the right System Settings pane); set the Globe/Fn key to "Do Nothing"; say hello out loud; watch Clack point at something; circle something and ask about it; try dictation in a sample text box; check the model download/status.

### 19.2 Gotchas

- **Signing:** macOS ties permissions to the code signature. Sign development builds with a stable Apple Development identity, not ad-hoc "Sign to Run Locally", or every rebuild loses permissions.
- **Fn/Globe key:** macOS may grab it (emoji picker, dictation, input source). Onboarding instructs: System Settings > Keyboard > "Press 🌐 key to" > Do Nothing. Some external keyboards have no Fn key, so the dictation chord must be rebindable.
- **Exclude own windows** from capture, or drawings and the buddy end up in the model's screenshot.
- **Non-activating panels** for cards and 3D, so the user's app keeps focus (insertion depends on it).
- **Full-screen apps:** overlay collection behavior must include `.fullScreenAuxiliary`.
- **Retina:** F is 2x, D is points. Never mix them; always go through `coords.py` / `DisplayMap`.
- **Multiple displays:** v1 captures only the display under the cursor at chord-down. Overlay panels exist on every display; draw only on the turn's display.
- **Screen Recording re-confirmation:** newer macOS versions may periodically ask the user to re-confirm screen capture access. Handle capture errors gracefully: show a toast with a button to the settings pane.
- **Electron AX:** set `AXManualAccessibility` (Section 11.1).
- **Wired memory:** never auto-raise `iogpu.wired_limit_mb`. Show the command in Quality setup only.

---

## 20. Metrics, tests and evals

### 20.1 Turn metrics (`metrics/turns.jsonl`)

`turn_id, mode, profile, engine, model, t_chord_down, t_screenshot_ready, t_warm_done, t_chord_up, t_stt_final, t_first_token, t_first_sentence, t_first_audio, t_done, prefill_tokens_new, prefill_tokens_cached, image_tokens, gen_tokens, decode_tps, points_total, points_snapped, interrupted`. Times are in ms, monotonic clock. Home > Debug shows a rolling median of `t_first_audio - t_chord_up`.

### 20.2 Unit tests (required)

- `parse/tags.py`: tags split across chunks (`"[PO"` + `"INT:12,40:Save]"`), CARD body containing `:` and `,`, malformed numeric tags dropped, literal `[1]` and `[sic]` kept as text, a TYPE block spanning many chunks and a TYPE block left unclosed at the end, SEEN at the end never spoken, a tag before any text gets idx 0, `<think>` stripping.
- `tts/chunker.py`: first-chunk rule, abbreviations and decimals, the 30-word cap, idx assignment for tags.
- `vision/coords.py`: every format, rounding to multiples of 32, I↔D round trip within 1 pt, crop mapping, clamping, multi-display offsets.
- `vision/snap.py`: label match beats distance, container exclusion, threshold behavior, empty AX list.
- `vision/strokes.py`: point / circle / scribble / ignore classification.
- `dictation/guards.py`, `dictation/vocab.py`: wrapper rejection, length bounds, newline collapse, em dash replacement, diff to vocab entries.
- `scene3d/validate.py`: valid examples pass; duplicate ids, NaN values, too many parts, unknown shapes fail; camera fit is correct.
- `memory/store.py`: REMEMBER dedupe and replace, FORGET match threshold, VOLATILE cap.
- Protocol fixtures decode in Python and Swift.
- Swift: `ChordStateMachine` (hold, tap, double-tap, cancel on key press), `DisplayMap` conversions.

### 20.3 Initial latency targets (revise after Phase 0)

| Metric | Balanced target | Stretch |
|---|---|---|
| Talk: chord up → first audio (with warm image prefix) | ≤ 1.5 s | ≤ 1.0 s |
| Talk: chord up → first audio (no warm image) | ≤ 3.0 s | ≤ 2.0 s |
| Dictation: release → text inserted (≤ 15 s speech, cleanup on) | ≤ 0.8 s | ≤ 0.5 s |
| POINT/drawing visible after its sentence's audio starts | ≤ 100 ms | ≤ 50 ms |
| Interrupt: Esc → silence | ≤ 100 ms | ≤ 50 ms |

Rule of thumb to keep in mind: speech is about 3 to 4 tokens per second, so decode speed above ~10 tok/s is enough for talk. **Prefill (images especially) is the real bottleneck**, which is why Section 7 exists.

### 20.4 Pointing eval

- `make_pointing_set.py`: a debug menu item in the shell, "Capture eval sample", saves F + the AX snapshot + metadata to `bench/fixtures/pointing/raw/` (debug builds only, gitignored). The script auto-generates questions from titled AX elements (buttons, menu items, checkboxes, tabs, links), e.g. "Where is the 'Export' button?", with ground truth = the element frame. Add a hand-written `manual.jsonl` with at least 15 targets in apps with poor AX (canvas editors, games, image content) so snapping doesn't inflate the score.
- Target set: 150+ questions across System Settings, Finder, Safari/Chrome, VS Code, Xcode, Notes, Slack/Discord, and one creative app.
- `pointing_eval.py`: reports hit rate (point inside the box) for raw model output, after snap, and after zoom refine, plus median distance, broken down per app and per AX/manual subset.

### 20.5 Other evals

- `scene_eval.py`: 15 prompts (V8 engine, DNA double helix, caffeine molecule, bicycle, human eye, CPU cooler, suspension bridge, Eiffel Tower, heart, jet engine, guitar, camera lens, wind turbine, cell, house frame). Reports the valid-after-repair rate (target ≥ 90%), part counts and generation time. Save renders (offscreen WebGL capture) for a manual look.
- `dictation_eval.py`: 20 utterances the owner records (stored locally, gitignored) with reference text. Reports WER raw vs cleaned, **added-word count (must be 0)**, and latency.
- `stt_tts_bench.py`: Parakeet finalize latency for 3 s and 10 s clips; Kokoro time to first audio.

---

## 21. Phases and acceptance criteria

### Phase 0: Measure and decide (spike)

1. Record the hardware: `sysctl -n machdep.cpu.brand_string`, `sysctl hw.memsize`, `sw_vers`, `sysctl iogpu.wired_limit_mb`. Write `bench/results/hardware.md`.
2. Set up `brain/` with uv. Install `llama.cpp` (Homebrew), `mlx`, `mlx-vlm`, `mlx-lm`, `parakeet-mlx`, `mlx-audio`.
3. Get the models: Qwen3.5-9B (MLX 4-bit + GGUF Q4_K_M with mmproj), Qwen3.5-2B (MLX 4-bit), Qwen3.8-27B (GGUF IQ3_M or UD-Q3_K_XL + mmproj; MLX 3-bit if available and trustworthy).
4. `bench/ttft.py`: using a fixed system prompt (~1,200 tokens), 6 text-only history turns, a 1280x832 screenshot and a 10-word question, measure for each engine × model:
   - **A** cold (nothing cached)
   - **B** warm text (L1+L2 cached, image + question new)
   - **C** warm image (everything except the question cached)
   - also: vision-encode time, prefill tok/s, decode tok/s, peak memory (psutil + `memory_pressure`)
   - for llama-server, try the checkpoint flags and record whether logs show "forcing full prompt re-processing"
5. Implement the MLXEngine staged-prefill prototype (Section 7.4). **Time-box: 2 days.**
6. `bench/coords_calibration.py` (Section 10.3) for the 9B and the 27B.
7. `bench/stt_tts_bench.py`.
8. Test the Quality profile under real conditions: 27B + Parakeet + Kokoro resident with Safari and an editor open. Record memory pressure and whether swapping occurs.

**Acceptance:** `docs/reports/phase-0.md` has all tables and a decisions section: default engine, talk model, `max_image_side`, `coord_format` per model, whether Quality is viable on this machine, and revised latency targets. `config/models.toml` is updated.

### Phase 1: MVP, talk + point (local Clicky)

Shell menu bar app with onboarding for permissions; Control+Option push-to-talk; mic streaming; SCK screenshot excluding own windows; brain server; Parakeet STT; engine with the L1/L2/L3 layering (warm image if Phase 0 proved it works); TagParser; chunker; Kokoro playback; buddy cursor with POINT flights; captions; Esc/new-chord interrupt; turn metrics.

**Acceptance:**
- In System Settings, "where do I turn on Night Shift?" produces a spoken answer and the buddy lands within the right control's frame. Run 10 different apps or questions; at least 6 land correctly (snapping not built yet).
- Median `t_first_audio - t_chord_up` is within the Phase 0 revised target over 20 turns.
- Interrupt works in < 100 ms. All Phase 1 unit tests pass.

### Phase 2: Pointing accuracy, circling, drawings, cards, typed questions, walkthroughs

AX snapshot + snap; zoom refine (setting); stroke capture + trail + crop; rough.js drawing layer with all shapes; cards; double-tap Control text box; walkthrough behavior (prompt rules + the "next step" flow; the model sees a fresh screenshot each step); pointing eval tooling and dataset.

**Acceptance:**
- Pointing eval: report raw vs snapped hit rates. Snapped hit rate is at least 15 points above raw, and at least 75% on the AX subset.
- Circling a chart region and asking "what does this spike mean?" yields an answer that is about the circled region (manual check, 5 cases).
- Drawings appear in sync with speech (≤ 100 ms) and clear correctly.
- Decide `presence_penalty` for talk (1.5 vs 0.5) from the eval and record it.

### Phase 3: Dictation and drafting

Chord state machine with Fn+Control hold/double-tap; live bubble; cleanup + guards; AX/paste insertion with layout-aware Cmd+V, pasteboard restore and the transient marker; newline collapse; secure-field refusal; edit watcher + vocab; `[TYPE]` drafting via talk.

**Acceptance:**
- Dictation works in Notes, TextEdit, Safari and Chrome text areas, Slack or Discord (Electron), the VS Code editor, and Terminal (no command runs from dictation).
- `dictation_eval`: zero added words; cleaned WER ≤ raw WER.
- Release-to-insert latency is within target.
- Correcting a word within 20 s adds it to the dictionary, and the next dictation uses the corrected spelling.

### Phase 4: Memory and 3D

Memory store (PROFILE, VOLATILE, REMEMBER/FORGET, SEEN, screen log, daily summaries); conversation logs; 3D pipeline (prompt, schema, validate/repair, panel, click-to-ask, FOCUS3D, explode, persistence); open-scene part list in L3.

**Acceptance:**
- "Remember that I prefer short answers" changes the answer style in the next conversation.
- "What was I looking at a few minutes ago?" is answered from SEEN lines.
- `scene_eval` valid-after-repair ≥ 90% on Balanced. Clicking a part produces a relevant spoken explanation, and FOCUS3D highlights the right part.

### Phase 5: Home window, settings, polish

Home window (conversation history with replayable 3D scenes and cards, profile switcher with memory status, model load/unload, hotkey rebinding, voice/captions, dictation dictionary editor, memory file editor, routines placeholder, debug metrics); the Quality profile switch flow with memory checks and the sysctl guidance; error states and recovery (brain restart, runtime down, permission revoked).

**Acceptance:** all settings persist and apply without restart (except profile switch, which reloads models with a visible status); killing the brain process recovers automatically within 5 s.

### Phase 6: Agents

Jobs, tool loop, tools from Section 17.2, permission gate with voice answers, drive mode with the kill switch, AppleScript integrations (create a note, add a reminder, read today's calendar), MCP client, routines.

**Acceptance:**
- "Add a reminder to call the dentist tomorrow at 10" creates the reminder after one permission prompt.
- "Make a folder on my desktop with three markdown files summarizing this page" works with permission prompts.
- Drive mode: "Turn on Night Shift" completes using AX press where possible; moving the mouse stops it instantly.
- A routine created by voice runs on schedule and pauses after 3 forced failures.

### Phase 6b (optional): Personas

---

## 22. Risks and open questions

| Risk | Impact | Mitigation |
|---|---|---|
| Hybrid-architecture prompt caching does not work in llama-server | Slow talk turns (full re-prefill) | MLXEngine staged prefill (Section 7.4); smaller images; text-only history |
| M-RoPE staged prefill in MLX is tricky | Phase 0 slips | 2-day time-box, then fallback (warm only L1+L2) |
| 9B grounding is too imprecise | Wrong points | AX snap, zoom refine, AX-in-prompt flag, eval-driven tuning |
| 27B on 24 GB causes memory pressure or a freeze (wired memory cannot be reclaimed) | System hangs | Q3 quant, wired limit ≤ 19 GB, Quality is opt-in, one LLM resident, refuse switch under pressure |
| macOS permission churn during development | Lost time | Stable signing identity |
| Fn key unavailable or intercepted | Dictation chord fails | Onboarding instruction; rebindable chords |
| Unofficial "Qwen3.8-9B" repos | Wrong model, confusing benchmarks | Use only official Qwen repos or trusted quantizers |
| 3D quality from the 9B is mediocre | Weak 3D demos | Eval; Quality profile for 3D; prompt example; part count limits |
| Copying open-source Clicky code | License compliance | Keep the MIT notice; no HeyClicky branding |

**Open questions** for the owner (do not block on them; use the defaults):
1. Default TTS voice: start with `af_heart`; the owner may pick another Kokoro voice.
2. Should dictation support spoken commands ("new line", "delete that")? Default: no in v1.
3. Multilingual speech-to-text: v1 is English (Parakeet v2). Add a multilingual model later if needed.

---

## Appendix A: References

- HeyClicky site and changelog (feature reference): https://www.heyclicky.com/ , https://www.heyclicky.com/changelog
- Open-source Clicky (MIT, Swift, architecture reference): https://github.com/farzaa/clicky
- Qwen3.8-27B model card: https://huggingface.co/Qwen/Qwen3.8-27B
- Qwen3.5-9B model card: https://huggingface.co/Qwen/Qwen3.5-9B
- Qwen3.8-27B GGUF quants (sizes): https://huggingface.co/bartowski/Qwen3.8-27B-GGUF
- llama.cpp hybrid-model prompt re-processing issue: https://github.com/ggml-org/llama.cpp/issues/22384
- Qwen3-VL coordinate format (0 to 1000): https://deepwiki.com/QwenLM/Qwen3-VL/5.2-spatial-understanding-and-2d-grounding
- UI-Venus (GUI grounding fine-tune of Qwen3.8-27B, a possible future pointing model): https://raw.githubusercontent.com/inclusionAI/UI-Venus/LBS/README.md
- parakeet-mlx: https://github.com/senstella/parakeet-mlx
- mlx-audio (Kokoro TTS on MLX): https://pypi.org/project/mlx-audio/
- MLX wired limit note: https://ml-explore.github.io/mlx/build/html/python/_autosummary/mlx.core.set_wired_limit.html

