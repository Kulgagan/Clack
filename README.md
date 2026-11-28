<p align="center">
  <img src="assets/Logo%20with%20wordmark%401x.png" alt="Clack" width="600">
</p>

A local, screen-aware voice buddy for macOS that lives next to your cursor. Hold
Control+Option and talk: Clack looks at the display under your cursor, answers out
loud, points at things with a buddy cursor, draws on the screen and in quick diagrams, builds
3D models you can click, drafts text into the app you are in, does system-wide
dictation, remembers you in plain markdown files and (opt-in) runs agent tasks with
permission prompts.

Every model (speech-to-text, LLM, text-to-speech) runs on the Mac. Nothing is sent to
the cloud.

- Full design: [`clack-build-doc.md`](clack-build-doc.md)
- What was built, measured and changed, phase by phase: [`docs/reports/`](docs/reports/)

---

## Download

**[Download Clack for Mac (Clack.dmg)](https://github.com/Kulgagan/assisty/releases/latest/download/Clack.dmg)**.
The link always gets the latest release.

[![Downloads](https://img.shields.io/github/downloads/Kulgagan/assisty/total?label=downloads)](https://github.com/Kulgagan/assisty/releases)

### System requirements

- **macOS 14.2 (Sonoma) or later.**
- **Apple Silicon (M1 or later).** Intel Macs are not supported, because the models run on
  Apple's MLX framework, which needs Apple Silicon.
- **16 GB of memory at minimum, 24 GB recommended.**
- **About 13 GB of free disk** for Clack's engine and models.
- **An internet connection for the first launch** (about 11 GB to download). After that,
  Clack works offline.

You don't need to install anything else. Python, the libraries, the tool that installs
them (uv) and the models are all set up by Clack itself.

### Install

1. Open `Clack.dmg` and drag **Clack** onto the **Applications** folder.
2. Open Clack from Applications. The first time, macOS asks you to confirm (see
   [First launch](#first-launch-open-anyway) below). Clack runs in the menu bar and has no
   Dock icon.
3. Grant the permissions the welcome window asks for (see [Permissions](#permissions)).

While you do step 3, the welcome window shows Clack getting ready, with a progress bar for
each part:

| Part | Download | What it is |
|---|---|---|
| Engine | about 0.5 GB | Python and the libraries Clack's brain runs on |
| Speech recognition | 2.5 GB | Parakeet, turns your voice into text |
| Voice | 0.4 GB | Kokoro, Clack's spoken voice |
| Small model | 1.8 GB | Qwen3.5-2B, cleans up dictation |
| Main model | 6.0 GB | Qwen3.5-9B, sees the screen and answers |

This happens only once. Depending on your connection it takes from a few minutes to about an
hour, and you can keep using your Mac meanwhile. If the connection drops or the disk fills
up, the window says so and Clack tries again by itself. Interrupted downloads pick up where
they stopped.

### First launch: "Open Anyway"

Clack isn't signed by an Apple-identified developer (there is no paid Developer ID or
notarization), so macOS blocks it the first time you open it:

1. Open Clack from Applications. macOS says it can't verify the app. Click **Done**.
2. Open **System Settings > Privacy & Security** and scroll down to the **Security** section.
3. Next to the message about Clack, click **Open Anyway**, then confirm with your password.

You only need to do this once for each version you install.

**If macOS says "Clack is damaged and can't be opened"**, the app is fine. macOS's
download quarantine flag is getting in the way. Clear it in Terminal and open Clack again:

```sh
xattr -dr com.apple.quarantine /Applications/Clack.app
```

### Permissions

On first launch, Clack's onboarding window asks for these. You grant each one in
**System Settings > Privacy & Security**:

| Permission | Where in Privacy & Security | What Clack uses it for |
|---|---|---|
| Microphone | Microphone | Hearing you while you hold the talk or dictation hotkey |
| Screen Recording | Screen Recording ("Screen & System Audio Recording" on macOS 15 and later) | Seeing the display under your cursor |
| Accessibility | Accessibility | Reading on-screen controls, pointing at them, typing into the focused field |
| Input Monitoring | Input Monitoring | Global hotkeys (Control+Option, Fn+Control) |
| Automation | Automation | Only if you turn on agents: Reminders, Notes and Calendar |

If a switch is on but Clack still shows that permission as missing, quit Clack from the
menu bar and open it again.

**After updating to a new version you may have to grant the permissions again.** macOS
ties each permission to the exact build of an app that isn't from an identified developer,
so it may see a new version as a different app. If a permission looks switched on but
Clack says it's missing, select Clack in that list, remove it with the **–** button, and
grant it again.

**To update**, quit Clack from the menu bar, download the new `Clack.dmg`, and drag Clack
to Applications, replacing the old copy. Your settings, memory and models are kept. If
the new version needs new libraries, Clack fetches just those on its next launch.

**To uninstall**, quit Clack, delete it from Applications, and delete these folders to
free the space (about 13 GB):

- `~/Library/Application Support/Clack`: settings, memory, engine
- `~/Library/Caches/Clack`
- the `models--mlx-community--*` folders in `~/.cache/huggingface/hub`: the models

---

## Status

All six phases of the build doc are implemented. Each one was checked with unit tests
and benchmarks (125 Python tests, 22 Swift tests). Numbers below were measured on the
development machine: a MacBook Air M3 with 24 GB.

| Phase | Feature | State | Measured |
|---|---|---|---|
| 0 | Measure and decide (engine, image size, coordinate format) | Done | 0.29 s to first token once the screenshot is warm |
| 1 | Talk + point: push-to-talk, buddy cursor, captions, interrupt | Done | Median 3.1 s from releasing the hotkey to first audio (about 1.3 s when the image is already warm) |
| 2 | Pointing accuracy, circling, drawings, cards, typed questions, walkthroughs | Done | 78% of points on target after grounding + snapping, vs 50% raw (synthetic screens) |
| 3 | Dictation, cleanup, learned vocabulary, drafting into the focused field | Done | 381 ms release to text ready; cleanup adds 0 words; word error rate 7.7% → 1.3% |
| 4 | Memory (PROFILE / VOLATILE / screen log / daily summaries) and 3D models | Done | 93% of 3D scenes valid after repair; generation takes a median of about 2 minutes |
| 5 | Home window, settings, error recovery | Done | Settings apply without restart; brain recovers 1.8 s after a crash |
| 6 | Agents: jobs, tools, permission prompts, drive mode, routines, MCP | Done, off by default | 3 / 3 smoke scenarios pass (with simulated tool results) |
| 6b | Personas | Not started | Optional in the build doc |

### Not yet verified

These need a person at the Mac with permissions granted. The list for each phase is at
the end of its report.

- **Pointing on real apps.** All pointing numbers so far come from synthetic screens.
  Capture real samples with Debug > "Capture eval sample", then run
  `bench/make_pointing_set.py` and `bench/pointing_eval.py`. Dense, small-text settings
  screens are the known weak spot (56% after snapping).
- **Dictation with a real voice.** The eval so far used Kokoro-generated speech. Record
  20 utterances in `bench/fixtures/dictation/` and check insertion in Notes, Safari,
  Chrome, Slack, VS Code and Terminal.
- **Agents against real apps.** Reminders, Notes, Calendar, drive mode and its
  mouse-move kill switch.
- **Daily summaries** after leaving it running overnight.

### Known limitations

- **The Quality profile (27B) is not practical on 24 GB.** It pushed memory pressure to
  "warn" on its own and reads prompts at about 27 tok/s, too slow for voice. It stays
  opt-in, and switching to it is refused under memory pressure.
- **Ollama limits the 27B to its default 4,096-token context**, because it ignores the
  context size requested over its OpenAI-compatible API. Set `OLLAMA_CONTEXT_LENGTH`
  or create a Modelfile alias with a larger `num_ctx`.
- **3D models are slow and uneven** with the 9B: about 2 minutes each at 14 tok/s, and
  complex subjects (molecules, cells, a DNA helix) come out weak.
- **Long sessions can swap.** After hours of heavy use alongside a browser and editors,
  swap reached 9 GB and the same prefill work ran about 55% slower.

---

## Platform: macOS on Apple Silicon only

Clack runs **only on Apple Silicon Macs (M1 or later) with macOS 14.2 or later**. It
does not run on Windows, Linux or Intel Macs. Windows support is a non-goal of v1 (build
doc, section 1.2).

### Apple-only dependencies

| Layer | Depends on | Used for |
|---|---|---|
| Shell (`shell/`) | Swift, AppKit | Menu bar app, overlay panels, Home window |
| | ScreenCaptureKit | Native-resolution capture of the display under the cursor, excluding Clack's own windows |
| | Accessibility API (AXUIElement) | Element snapshots for snapping, text insertion, secure-field detection, edit watching, drive-mode presses |
| | CGEventTap, CGEvent | Global hotkey chords, mouse trail, synthetic clicks and keys |
| | AVAudioEngine | 16 kHz mic capture with a 300 ms pre-roll |
| | WebKit (WKWebView) | rough.js drawings, the Three.js 3D panel, the Home UI |
| | Text Input Sources (TIS) | Finding the layout-correct key code for Cmd+V |
| Brain LLMs | `mlx`, `mlx-lm`, `mlx-vlm` | Running the Qwen models on the Apple GPU |
| Speech | `parakeet-mlx`, `mlx-audio` | Parakeet speech-to-text and Kokoro text-to-speech on MLX |
| System info | `sysctl` | Total RAM, memory pressure level, GPU wired-memory limit |
| Agent tools | `osascript` (AppleScript) | Reminders, Notes, Calendar and general app scripting |
| Data paths | `~/Library/Application Support/Clack/`, `~/Library/Logs/Clack/` | Settings, memory, history, logs |

The parts that are not tied to the Mac are the WebSocket protocol, tag parser, sentence
chunker, memory store, 3D validation, Home UI and the OpenAI-compatible engine. A port
to another OS would need a new shell (screen capture, UI Automation, input hooks) and
new model backends, and would lose the staged-prefill speedups described below.

### How it is optimized for the Mac

- **Unified memory budget.** On Apple Silicon the CPU and GPU share RAM, and macOS lets
  the GPU wire only about 75% of it (about 18 GB on a 24 GB Mac). The Balanced profile
  is sized to about 10 to 12 GB in total, leaving room for macOS and your apps. Only one
  big LLM is ever resident.
- **In-process MLX engine with staged prefill** (`llm/mlx_engine.py`). The prompt is
  built in layers that are prefilled at different times:
  - **L1** (system prompt and memory) at startup.
  - **L2** (conversation history) in idle time after each turn.
  - **L3** (the screenshot, then the `[screen]` line after it) *while you are still talking*.

  On release only your transcript is new. Only new tokens are fed, by diffing against
  the cached token list. Checkpoints store the 9B's small recurrent state plus KV-cache
  offsets, so rolling back costs almost nothing. This took time to first token from
  16.3 s cold to 0.29 s with a warm image (0.24 s since the screen line is read early
  too). A generic llama.cpp/Ollama server cannot do this for Qwen3.5's hybrid architecture.
- **Kept prompt start.** L1 takes 10 to 15 s to prefill. A new conversation (after 10
  minutes idle, "new chat") starts from a copy of the last one's L1 cache instead: about
  0.02 s, or 0.4 s when only your memory changed. The part of the system prompt before
  your memory (no user data) is also kept on disk, so launches skip it too.
- **Pipelined decoding.** Each decode step queues the next token's forward pass on the GPU
  before handing out the current token, so the GPU never waits for Python between tokens
  (the mlx_lm pattern): 9% faster on the 9B, 18% on the 2B, with identical output.
- **One GPU worker with priorities** (`mlx_worker.py`). All MLX work runs on a single
  thread with a priority queue. Prefill runs in 128-token chunks so speech-to-text and
  text-to-speech can cut in between, at a 3% throughput cost.
- **Grounding on a fork.** Pointing coordinates are re-asked on a fork of the
  conversation taken right after the screenshot. The fork reuses the warm image
  prefix, so each precise point costs about 1 s and runs in the background.
- **Accessibility snapping.** Model points are snapped to real on-screen elements
  read through the Accessibility API, which corrects most near misses on native apps.
- **Memory-pressure awareness.** The brain reads `kern.memorystatus_vm_pressure_level`
  and refuses to load the 27B under warn or critical pressure. Home shows the
  `iogpu.wired_limit_mb` guidance, capped at 19456 MB (Clack never runs `sudo`).
- **Native capture and privacy.** ScreenCaptureKit excludes Clack's windows, and all
  panels set `sharingType = .none`. Screenshots and audio live in memory for one turn.
- **Lifecycle.** The app launches the brain with a stdin "lifeline". If the app dies,
  the brain exits instead of holding about 10 GB of models.

---

## Models

### Profiles and roles

Each job ("role") is pinned to one model by the active profile in
[`config/models.toml`](config/models.toml). There is no automatic chain of "try model A,
then model B". The profile decides, and you switch profiles explicitly in Home >
Settings.

| Role | What it does | Balanced (default) | Quality (opt-in) |
|---|---|---|---|
| `talk` | Voice answers, screen vision, pointing/drawing tags, drafting | Qwen3.5-9B 4-bit, MLX | Qwen3.8-27B Q4_K_M, Ollama |
| `scene3d` | JSON 3D scene generation | Qwen3.5-9B | Qwen3.8-27B |
| `summary` | Daily summaries | Qwen3.5-9B | Qwen3.8-27B |
| `agent` | Agent tool loop | Qwen3.5-9B | Qwen3.8-27B |
| `cleanup` | Dictation cleanup | Qwen3.5-2B 4-bit, MLX | Qwen3.5-2B (same) |
| Speech-to-text | | Parakeet TDT 0.6B v2 (`parakeet-mlx`) | same |
| Text-to-speech | | Kokoro-82M bf16 (`mlx-audio`), voice `af_heart` | same |

Thinking is turned off for every role. Sampling follows the Qwen model card
(temperature 0.7, top_p 0.8, top_k 20), with per-role overrides:

| Role | Override |
|---|---|
| `talk` | presence penalty 0.5 |
| `scene3d` | temperature 0.4, presence penalty 0 |
| `cleanup` | temperature 0.2, presence penalty 0 |

### Why these models

- **Qwen3.5-9B (4-bit, MLX)** is the main brain.
  - **Fits.** About 6 to 7 GB including vision, the largest capable vision model that
    fits alongside everything else in about 10 to 12 GB.
  - **Sees and points.** It reads screenshots and answers on a 0 to 1000 coordinate
    grid. Calibration gave a 4.5 pt median error on synthetic buttons at 1024 px
    images.
  - **Fast enough to speak.** It decodes at 13 to 16 tok/s, above the roughly 10 tok/s
    speech needs, and its hybrid architecture makes the staged prefill above cheap.
- **Qwen3.5-2B (4-bit, MLX)** cleans up dictation.
  - **Small job, small model.** Cleanup only removes fillers and fixes punctuation, so
    a small model is enough.
  - **Fast and light.** Median 253 ms per cleanup, about 1.75 GB.
  - **Safe.** It added 0 words in the eval, and the guards reject any output that
    changes meaning.
- **Parakeet TDT 0.6B v2** transcribes speech.
  - **Fast and accurate.** About 0.25 s to transcribe a whole clip on release, with 0%
    word errors on the benchmark clips.
  - **Run once on release.** Its streaming mode was slower than real time here, so
    Clack runs a single pass when you let go of the key and re-transcribes in the
    background for live partials.
  - **English only** (v2).
- **Kokoro-82M** speaks the answers.
  - **Tiny.** About 170 MB.
  - **Quick to start.** About 170 ms to synthesize the first sentence.
  - **Pipelined.** Sentence k+1 is synthesized while sentence k plays. 11 voices are
    selectable in Home.
- **Qwen3.8-27B (Quality)** is the smarter option for machines with more headroom, using
  the owner's existing Ollama build through the OpenAI-compatible engine. On 24 GB it
  causes memory pressure and reads prompts too slowly for voice, so it stays opt-in. A
  smaller IQ3_M GGUF served by `llama-server` (the `managed` runtime) may fit better.
- **Not used: any repo named "Qwen3.8-9B".** These are unofficial distillations of
  Qwen3.5-9B.

### Load order and switching

At startup (`brain/clack_brain/runtime.py`) models load in this order:

1. Parakeet (speech-to-text)
2. Kokoro (text-to-speech)
3. The cleanup model (Qwen3.5-2B)
4. The remaining profile models (Qwen3.5-9B on Balanced, the 27B on Quality)

Loading takes about 20 s on the first launch and about 11 s after that (the start of the
prompt is kept on disk), and the menu bar shows the status.

Switching to Quality works like this:

- **Pressure check first.** If memory pressure is warn or critical, the switch is
  refused and you stay on Balanced.
- **One big LLM at a time.** The 9B is unloaded before the 27B loads, with a "Loading
  quality model..." status.
- **No per-request routing on 24 GB.** Routing between the 9B and 27B per request is
  allowed only on Macs with 48 GB or more.
- **Bad setting.** An unknown profile name in `settings.toml` falls back to Balanced.

### Fallbacks within a turn

These are the places where Clack tries one thing and falls back to another:

| Step | First | Then |
|---|---|---|
| Pointing | The grounding pass's precise point | The reply's own guess (only if grounding gives no answer). Either is snapped to the best Accessibility element or line of on-screen text (score ≥ 0.55); if neither matches, a close-up zoom re-aims it (setting `pointing.zoom`, on by default; always on for agent clicks). |
| Dictation cleanup | 2B cleanup (for 4+ words) | The raw transcript, if cleanup times out after 1.2 s, errors, or fails the guards |
| Text insertion | Accessibility (set the selected text and verify it) | Paste with layout-aware Cmd+V, restoring the clipboard after 250 ms. Multi-line drafts always paste. |
| Agent tool calls on the 27B | Native OpenAI `tools` | Parsing `<tool_call>` XML from the text |
| Agent jobs with `agents.quality_when_idle` | Swap to the 27B after 2 minutes idle | Stay on the 9B if memory pressure refuses the swap |
| 3D scene | First generation | One repair round with the validation errors, then "I couldn't build that model" |

If the Quality engine (Ollama) is down, the turn reports an error. It does not fall back
to the 9B.

---

## Pieces

| Part | Tech | Where |
|---|---|---|
| Shell: hotkeys, mic, screen capture, Accessibility, overlays, insertion, drive mode | Swift, AppKit, ScreenCaptureKit, WebKit (SwiftPM package) | `shell/` |
| Brain: STT, prompts, LLM engines, tag parser, TTS and playback, memory, 3D, dictation, agents, Home UI | Python 3.12, MLX, FastAPI | `brain/` |
| Protocol: one localhost WebSocket, JSON + PCM16 audio | pydantic models mirrored as Codable | `brain/clack_brain/protocol.py`, `protocol/fixtures/` |
| Model profiles | TOML | `config/models.toml` |
| Benchmarks and evals | Python, results in `bench/results/` | `bench/` |

## Requirements

- Apple Silicon Mac, macOS 14.2 or later. Built and measured on an M3 with 24 GB; 16 GB
  will be tight with Balanced.
- [uv](https://docs.astral.sh/uv/) (`brew install uv`) and the Xcode Command Line Tools
  (full Xcode is not needed).
- About 12 GB of disk for models and the Python environment.
- Optional, for Quality: [Ollama](https://ollama.com) with `qwen3.8:27b`.

## Setup

This builds Clack from source. To just use it, see [Download](#download).

```sh
# 1. Python environment
cd brain && uv sync && cd ..

# 2. Models (Balanced)
hf download mlx-community/Qwen3.5-9B-4bit --local-dir ~/models/Qwen3.5-9B-mlx-4bit
hf download mlx-community/Qwen3.5-2B-4bit --local-dir ~/models/Qwen3.5-2B-mlx-4bit
hf download mlx-community/parakeet-tdt-0.6b-v2
hf download mlx-community/Kokoro-82M-bf16

# 3. A stable local signing identity (keeps macOS permissions across rebuilds)
shell/scripts/make_dev_cert.sh

# 4. Build the app
shell/scripts/build_app.sh          # -> build/Clack.app
open build/Clack.app
```

### Quality models (optional)

Quality swaps the 9B for Qwen3.8-27B in the `talk`, `scene3d`, `summary` and `agent`
roles. The 2B cleanup model, Parakeet and Kokoro from the Balanced setup are still used,
so do the Balanced steps first. Expect the 27B to use about 15 to 19 GB, so close heavy
apps before switching (see [Known limitations](#known-limitations)).

**Option A: Ollama (what `config/models.toml` is set up for)**

```sh
# 1. Install Ollama and pull the model (Q4_K_M, about 17 GB)
brew install ollama
ollama pull qwen3.8:27b

# 2. Raise the context. Ollama ignores the 16K that Clack requests and defaults
#    to 4,096 tokens, which truncates the system prompt and screenshot.
OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

Keep `ollama serve` running. Clack connects to it at `http://127.0.0.1:11434/v1`
(`runtime = "external"` in `config/models.toml`); it does not start Ollama itself.

**Option B: llama-server with a smaller GGUF (may fit 24 GB better)**

An IQ3_M quant (about 13.9 GB, plus about 0.9 GB for the vision projector) is lighter
than Ollama's Q4_K_M. Download the GGUF and its `mmproj` file from an established
quantizer (bartowski, unsloth, ggml-org or lmstudio-community) into `~/models/`, then
install llama.cpp:

```sh
brew install llama.cpp
```

In `config/models.toml`, under `[models.qwen3_8_27b]`:

- set `base_url = "http://127.0.0.1:8080/v1"`
- set `runtime = "managed"`
- uncomment `managed_cmd`, and fix the file names in it if yours differ

With `managed`, the brain starts and stops `llama-server` itself. This path has not been
benchmarked yet.

**Raising the GPU memory limit (optional).** macOS lets the GPU wire about 18 GB on a
24 GB Mac. For the 27B you can raise that until the next reboot:

```sh
sudo sysctl iogpu.wired_limit_mb=19456   # never higher than 19456 on a 24 GB Mac
sudo sysctl iogpu.wired_limit_mb=0       # restore the default
```

Clack never runs `sudo` itself. Home > Settings shows the same guidance.

**Switching.** Open Home > Settings > Profile and choose Quality. The switch is refused
under memory pressure. The menu bar shows "Loading quality model..." while the 9B
unloads and the 27B loads.

### First launch

On first launch the onboarding window asks for four permissions:

- Microphone
- Screen Recording
- Accessibility
- Input Monitoring

It also explains how to set the Globe/Fn key to "Do Nothing".

The app starts the brain itself:

```sh
uv run --project brain clack-brain --port 0 --token <random>
```

The brain's log is `~/Library/Logs/Clack/brain.log`.

## Using it

| Do | How |
|---|---|
| Ask about the screen | Hold Control+Option, talk, release |
| Point or circle while asking | Move the mouse around the thing while holding the chord |
| Type a question | Double-tap Control |
| Dictate into any text field | Hold Fn+Control; double-tap Fn+Control for hands-free |
| Draft a reply into the focused field | Hold Control+Option: "reply saying I can make Thursday" |
| Stop talking | Esc, or press the chord again |
| Settings, history, memory, dictionary, routines, metrics | Menu bar > Open Home (Control+Command+A) |
| Agents (off by default) | Home > Settings > Agents, then "add a reminder to..." or a typed "agent, ..." |

All hotkeys can be rebound in Home > Settings.

## Development

```sh
# Run the brain in a terminal (restart it to pick up your edits)
cd brain && uv run clack-brain --port 8765 --token dev

# shell pointed at it
CLACK_BRAIN_URL=ws://127.0.0.1:8765/ws CLACK_BRAIN_TOKEN=dev build/Clack.app/Contents/MacOS/Clack

# drive the brain without the app (synthetic screen + Kokoro-spoken questions)
uv run --project brain python bench/fake_shell.py --turns 4

# tests
cd brain && uv run pytest              # Python unit tests + protocol fixtures
cd shell && swift test                 # Swift Testing: chords, DisplayMap, strokes, fixtures
uv run --project brain python protocol/gen_fixtures.py   # after changing protocol.py
```

Releases: `scripts/build-dmg.sh` builds `dist/Clack.dmg`. This is an ad-hoc signed,
arm64 app with the brain and `config/models.toml` bundled in `Contents/Resources` and uv in
`Contents/MacOS`, and it is never committed. The script bundles the uv on your `PATH`, or
the one in `UV_BINARY`. Pushing a `v*` tag runs `.github/workflows/release.yml`, which builds
the DMG and attaches it to a GitHub Release for that tag:

```sh
git tag v0.1.0 && git push origin v0.1.0
```

On every launch the downloadable app runs `uv sync --frozen --active --no-dev` before
starting the brain. The first time, this downloads Python and the libraries, and
`BrainProcess.swift` turns uv's output into the Engine progress bar. After that, the sync
just confirms nothing changed (about 20 ms). The environment, Python and uv's cache live in
Application Support and Caches, so nothing is ever written inside the app. Models whose
`~/models` folder is missing come from the `repo` named in `config/models.toml`.

Benchmarks (each writes to `bench/results/`):

| Script | Measures |
|---|---|
| `ttft.py` | Time to first token |
| `coords_calibration.py` | Coordinate format and accuracy |
| `stt_tts_bench.py` | Speech-to-text and text-to-speech speed |
| `pointing_eval.py` | Pointing hit rates (build real-capture sets with `make_pointing_set.py`) |
| `scene_eval.py` | 3D scene validity |
| `dictation_eval.py` | Dictation accuracy |
| `agent_smoke.py` | Agent scenarios |

## Privacy

- **Nothing is saved by default.** Screenshots and audio stay in memory for one turn.
  They are written to disk only if Debug > "Save screenshots and audio" is on, and a
  red dot then shows on the buddy.
- **The brain is local only.** It listens on 127.0.0.1 and requires a per-launch token.
- **Network use is limited.** The network is used only for model downloads and, if you
  enable them, the agents' web fetch tool or MCP servers.

## Data on disk

Everything lives in `~/Library/Application Support/Clack/`:

| Path | Contents |
|---|---|
| `memory/PROFILE.md`, `memory/VOLATILE.md` | What Clack remembers about you |
| `conversations/<date>/<id>.jsonl` | Turn records |
| `screen_log.jsonl` | What it saw on screen |
| `daily/<date>.md` | Daily summaries |
| `scenes/<id>.json` | Saved 3D scenes |
| `dictionary.json` | Learned dictation vocabulary |
| `routines.json` | Scheduled routines |
| `settings.toml` | Settings |
| `metrics/turns.jsonl` | Turn metrics |
| `cache/prefix-<id>.safetensors` | The 9B's prefilled start of the system prompt, before your memory (about 110 MB; safe to delete) |
| `brain-venv/`, `python/` | The downloaded app's engine: its Python environment and Python itself (about 1.8 GB; set up again on the next launch if deleted) |

The downloaded app also keeps uv's download cache and compiled Python files in
`~/Library/Caches/Clack/` (safe to delete). The models it downloads go to the Hugging Face
cache (`~/.cache/huggingface/hub/`). If you built from source and have the models in
`~/models/` (as in [Setup](#setup)), the app uses those instead of downloading them again.

Agent jobs work in `~/Clack/Jobs/<job_id>/`.

## Licenses

Third-party notices (Three.js, rough.js, the Caveat font, FrequencyWords) are in
[`LICENSES/`](LICENSES/).
