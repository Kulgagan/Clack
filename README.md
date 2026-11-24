# Sidekick

A local, screen-aware voice buddy for macOS that lives next to your cursor. Hold
Control+Option and talk: Sidekick looks at the display under your cursor, answers out
loud, points at things with a buddy cursor, draws on the screen, shows cards, builds
3D models you can click, drafts text into the app you are in, does system-wide
dictation, remembers you in plain markdown files and (opt-in) runs agent tasks with
permission prompts. Every model (speech-to-text, LLM, text-to-speech) runs on the Mac.

The full design is in [`docs/BUILD.md`](docs/BUILD.md); what was built, measured and
changed is in [`docs/reports/`](docs/reports/).

## Pieces

| Part | Tech | Where |
|---|---|---|
| Shell (hotkeys, mic, screen capture, Accessibility, overlays, insertion, drive mode) | Swift, AppKit, ScreenCaptureKit, WebKit | `shell/` |
| Brain (STT, prompts, LLM engines, tag parser, TTS + playback, memory, 3D, dictation, agents, Home UI) | Python 3.12, MLX | `brain/` |
| Protocol (one localhost WebSocket, JSON + PCM16 audio) | pydantic models mirrored as Codable | `brain/sidekick_brain/protocol.py`, `protocol/fixtures/` |
| Benchmarks and evals | | `bench/`, results in `bench/results/` |

Default models (Balanced profile): Qwen3.5-9B 4-bit (talk, vision, 3D, agents) and
Qwen3.5-2B 4-bit (dictation cleanup) on MLX, Parakeet TDT 0.6B v2 (speech-to-text),
Kokoro-82M (text-to-speech). The Quality profile uses Qwen3.8-27B through Ollama.

## Requirements

- Apple Silicon Mac, macOS 14.2 or later (built and measured on an M3 with 24 GB)
- [uv](https://docs.astral.sh/uv/) (`brew install uv`) and the Xcode Command Line Tools
- About 12 GB of disk for models and the Python environment
- Optional for Quality: [Ollama](https://ollama.com) with `qwen3.8:27b`

## Setup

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
shell/scripts/build_app.sh          # -> build/Sidekick.app
open build/Sidekick.app
```

On first launch the onboarding window asks for Microphone, Screen Recording,
Accessibility and Input Monitoring, and explains how to set the Globe/Fn key to
"Do Nothing". The app starts the brain itself (`uv run --project brain sidekick-brain
--port 0 --token <random>`); its log is `~/Library/Logs/Sidekick/brain.log`. Models load
in about 30 s; the menu bar icon shows the status.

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
# brain in a terminal, with hot reload of your edits on restart
cd brain && uv run sidekick-brain --port 8765 --token dev

# shell pointed at it
SIDEKICK_BRAIN_URL=ws://127.0.0.1:8765/ws SIDEKICK_BRAIN_TOKEN=dev build/Sidekick.app/Contents/MacOS/Sidekick

# drive the brain without the app (synthetic screen + Kokoro-spoken questions)
uv run --project brain python bench/fake_shell.py --turns 4

# tests
cd brain && uv run pytest              # Python unit tests + protocol fixtures
cd shell && swift test                 # Swift Testing: chords, DisplayMap, strokes, fixtures
uv run --project brain python protocol/gen_fixtures.py   # after changing protocol.py
```

Benchmarks (each writes to `bench/results/`): `ttft.py`, `coords_calibration.py`,
`stt_tts_bench.py`, `pointing_eval.py` (+ `make_pointing_set.py` for real captures made
with the menu bar's Debug > Capture eval sample), `scene_eval.py`, `dictation_eval.py`.

## Privacy

Screenshots and audio stay in memory for one turn and are never written to disk unless
Debug > "Save screenshots and audio" is on (a red dot then shows on the buddy). The
brain listens on 127.0.0.1 only and requires a per-launch token. The network is used
only for model downloads and, if you enable it, the agents' web fetch tool or MCP servers.

## Data on disk

`~/Library/Application Support/Sidekick/`: `memory/PROFILE.md`, `memory/VOLATILE.md`,
`conversations/<date>/<id>.jsonl`, `screen_log.jsonl`, `daily/<date>.md`,
`scenes/<id>.json`, `dictionary.json`, `routines.json`, `settings.toml`,
`metrics/turns.jsonl`. Agent jobs work in `~/Sidekick/Jobs/<job_id>/`.
