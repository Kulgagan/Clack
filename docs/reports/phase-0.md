# Phase 0 report: measure and decide

Date: 2026-11-23. All numbers measured on the target machine. Raw results are in `bench/results/`.

## Hardware (`bench/results/hardware.md`)

| | |
|---|---|
| Machine | MacBook Air, Apple M3 (4P + 4E CPU, 10-core GPU) |
| Memory | 24 GB unified (`hw.memsize` 25769803776) |
| OS | macOS 26.6.2 (25G83) |
| `iogpu.wired_limit_mb` | 0 (default, about 18 GB) |
| Display | built-in 2880x1864 px Retina (1440x932 pt) |
| Free disk at start | 24 GB (drive 95% full) |
| Toolchain | Command Line Tools only (Swift 6.1.2, SDK 15.5). No full Xcode. |

## Setup

- `brain/` is a uv project on Python 3.12.15: mlx 0.32.4, mlx-lm 0.32.2, mlx-vlm 0.8.1, parakeet-mlx, mlx-audio 0.6.8, misaki[en] + spaCy `en_core_web_sm` (Kokoro's English G2P, not listed in the doc but required).
- Models in `~/models`: `mlx-community/Qwen3.5-9B-4bit` (6.0 GB), `mlx-community/Qwen3.5-2B-4bit` (1.75 GB). Parakeet TDT 0.6B v2 and Kokoro-82M (bf16) live in the Hugging Face cache.
- Quality model: the owner's existing Ollama `qwen3.8:27b` (Q4_K_M, 17 GB). See deviations.
- llama.cpp was **not** installed: with no GGUF downloaded (disk) it had nothing to serve. The `managed` runtime code path exists for a future llama-server setup.

## 1. MLXEngine staged prefill (Section 7.4): works

Implemented in `brain/sidekick_brain/llm/mlx_engine.py`, inside the 2-day time-box (about half a day).

- Token-diff prefill: the full prompt is rendered with the chat template, compared with the cached token list (image tokens are keyed by image hash so two same-size images never collide), and only new tokens are fed.
- Checkpoints instead of trimming: a checkpoint stores the Gated DeltaNet recurrent arrays (small, fixed size) by reference and only the offset of the 8 full-attention KV caches. KV entries before an offset are never rewritten, so a checkpoint costs almost nothing and restore is O(layers).
- M-RoPE: positions for new tokens are computed incrementally from the running position and passed explicitly to the language model, mirroring `get_rope_index`. The vision tower runs only for images whose tokens are new.
- Warm prefix: render the final-style prompt with a sentinel and cut right after the last `<|vision_end|>` (or before the next `<|im_start|>` for closed messages), so the boundary is always a special token.
- Prefill runs in 128-token chunks on a single MLX worker thread with a priority queue, so speech-to-text and text-to-speech jobs can cut in between chunks (chunk 128 costs about 3% throughput vs 512: 194 vs 197 tok/s).

**Correctness:** greedy output of the staged path (L1 open, history extend, mark, image extend, transcript generate) is identical to a cold single-pass prefill and to mlx-vlm's own `generate()` on the same prompt. A second turn (rollback to the L2 mark, add the previous turn as text, new image) also works.

## 2. Time to first token (`bench/ttft.py`)

Fixed system prompt (1,200 tokens), 6 text-only history turns, a synthetic screenshot, a 10-word question. A = cold, B = L1+L2 cached, C = everything but the question cached. Medians of 3 runs (1024) and 2 runs (1280).

| Engine / model | Image | A cold | B warm text | C warm image | Warm-up of screen line + image | Decode | Peak MLX memory |
|---|---|---|---|---|---|---|---|
| MLX / Qwen3.5-9B 4-bit | 1024x672 (672 img tokens) | 16.3 s | 4.9 s | **0.29 s** | 5.9 s (vision 1.4 s + prefill 4.3 s) | 13.6 tok/s | 7.0 GB |
| MLX / Qwen3.5-9B 4-bit | 1280x832 (1040 img tokens) | 18.5 s | 6.9 s | **0.30 s** | 9.4 s (vision 2.6 s + prefill 6.7 s) | 15.5 tok/s | 7.0 GB |
| Ollama / Qwen3.8-27B Q4_K_M | 1024 | not completed (see 6) | | | | | |

Text prefill on the 9B is about 195 tok/s; image prefill about 165 tok/s. Decode is 13 to 16 tok/s, comfortably above the ~10 tok/s needed for speech.

## 3. Coordinate format (`bench/coords_calibration.py`)

Synthetic Retina screens (2880x1864, 10 to 14 labeled buttons plus distractor text), scaled to the model image. "Prompt A" gives no format; errors are scored under each hypothesis. "Prompt B" states the winning format explicitly.

| Set | Image side | Prompt | norm1000 median error | norm1000 hit rate | image_px median error | Warm-up |
|---|---|---|---|---|---|---|
| buttons (20 screens x 2) | 1024 | A | 4.3 pt | 100% | 281 pt | 5.0 s |
| buttons | 1280 | A | 2.8 pt | 100% | 198 pt | 8.4 s |
| buttons | 1536 | A | 2.8 pt | 100% | 260 pt | 13.0 s |
| buttons (12 x 2) | 768 | B (norm1000) | 7.5 pt | 100% | 543 pt | 2.9 s |
| buttons (12 x 2) | 1024 | A / B | 4.5 / 4.6 pt | 100% / 100% | 257 pt | 5.4 s |
| dense settings UI, 11 to 13 pt text (10 x 3) | 768 | A | 84 pt | **56.7%** | 458 pt | 3.0 s |
| dense settings UI | 1024 | A | 79 pt | **93.3%** | 240 pt | 5.5 s |

Qwen3.5-9B's native format is **norm1000** (a 0 to 1000 grid, like Qwen3-VL); `norm1` is meaningless and `image_px` is off by hundreds of points. Stating the format explicitly does not hurt. (Dense-UI median errors are large because many targets are full-width rows, so the center distance is large even when the point is inside the row; the hit rate is the meaningful number there.)

Step 4 of 10.3 (real screenshots from `bench/fixtures/pointing/`) could not run in Phase 0: that set is captured with the shell's "Capture eval sample" debug item (Phase 2), and this terminal has no Screen Recording permission. The dense synthetic set above stands in for small real UI text.

## 4. Speech (`bench/stt_tts_bench.py`)

Test speech synthesized with Kokoro, resampled to 16 kHz, fed as 20 ms frames.

| | 3 s clip | 10 s clip |
|---|---|---|
| Parakeet `transcribe_stream` (160 ms feeds), compute | 4.6 s (slower than real time) | 18.8 s |
| ... finalize latency | 608 ms | 830 ms |
| ... word error rate | 14% ("turn at night shift") | 0% |
| Parakeet offline pass over the whole clip | **265 ms** | **221 ms** |
| ... word error rate | 0% | 0% |

| Kokoro-82M (af_heart) | |
|---|---|
| First chunk "Sure, open the Displays settings," | 167 ms to synthesize 2.5 s of audio |
| "It's the blue Export button at the top right." | 188 ms for 2.8 s of audio |
| Load + warm-up | 20 s (includes spaCy / misaki G2P); the first real sentence was ~3.7 s slower until the warm-up used realistic text |

## 5. End-to-end check (brain only, `bench/fake_shell.py`)

A simulated shell streams Kokoro-spoken questions in real time ("Where is the Publish button?"), a synthetic 2880x1864 screenshot and turn.end. Four turns after startup:

| | Turn 0 | Turn 1 | Turn 2 | Turn 3 |
|---|---|---|---|---|
| Question held | 2.8 s | 3.1 s | 2.8 s | 2.9 s |
| STT final after chord up | 0.43 s | 0.57 s | 0.16 s | 0.69 s |
| Image warm-up done (from chord down) | 5.7 s | 4.1 s | 4.1 s | 4.1 s |
| Chord up to first audio | 4.4 s | 2.7 s | 2.9 s | 3.4 s |
| POINT inside the right button | yes | yes | no | yes |

Median chord-up to first audio: **3.1 s** when the question is about 3 s long. With a warm image the remaining cost is about 1.3 s (STT, the transcript prefill, the first sentence of decoding and its TTS).

## 6. Quality profile under real conditions

Loading the owner's Ollama `qwen3.8:27b` (Q4_K_M) with a browser and editors open:

- Ollama placed 14.7 GB of the 18.1 GB model on the GPU and the rest on the CPU (over the ~18 GB wired limit).
- Prefill was about **27 tok/s** (2,050 tokens in 77 s cold). Ollama does reuse its prompt cache for this hybrid model (2,046 cached tokens, 12.8 s on a repeat).
- Ollama's OpenAI endpoint ignored a 16K context request and truncated to its 4,096 default (setting `OLLAMA_CONTEXT_LENGTH` or a Modelfile alias would be needed).
- With only the 27B resident (Parakeet, Kokoro and the 2B **not** loaded), system memory pressure went to **warn**: 10% free, 10 GB of swap. Following the owner's instruction, the 27B benchmarks were stopped at warn. Unloading the model brought free memory back to 80%.

## Decisions

| Decision | Value | Why |
|---|---|---|
| Default engine | **MLXEngine** (in-process) | Staged prefill works; warm image TTFT 0.29 s |
| Talk model (Balanced) | Qwen3.5-9B 4-bit (MLX) | |
| `max_image_side` | **1024** | 1280 needs 9.4 s of warm-up; 768 only hits 57% of targets on dense small-text UIs vs 93% at 1024 |
| `coord_format` 9B | **norm1000** | Median error 4.3 to 4.6 pt at 1024 |
| `coord_format` 27B | `auto` (falls back to norm1000) | Not measured (see 6) |
| Quality viable on this machine? | **No** (with the Q4_K_M Ollama build) | Warn pressure from the model alone; 27 tok/s prefill is too slow for voice. Kept as an opt-in profile; refuses to switch under warn/critical pressure. An IQ3_M GGUF (~14 GB) via llama-server might fit if disk is freed. |
| Speech-to-text mode | Offline pass on release, background re-transcription for partials | Streaming API was slower than real time and less accurate here |
| Prefill chunk | 128 tokens | Keeps STT/TTS jobs responsive at a 3% throughput cost |

## Revised latency targets (Section 20.3)

| Metric | Doc target | Revised for this M3 |
|---|---|---|
| Talk: chord up to first audio, image warm by release | 1.5 s | **1.8 s** (measured ~1.3 s plus TTS jitter) |
| Talk: chord up to first audio, typical 3 s question (image not yet warm) | 3.0 s | **3.5 s** (measured median 3.1 s) |
| Dictation: release to text inserted (cleanup on) | 0.8 s | 0.8 s (STT 0.25 s + 2B cleanup, Phase 3 measures) |
| POINT visible after its sentence's audio starts | 100 ms | 100 ms |
| Interrupt: Esc to silence | 100 ms | 100 ms |

## Deviations from the build doc

1. **Quality model source:** the owner's Ollama `qwen3.8:27b` Q4_K_M via OpenAICompatEngine instead of a downloaded IQ3_M / UD-Q3_K_XL GGUF (owner's choice, disk space). No 9B GGUF, so no same-model MLX vs llama.cpp comparison.
2. **Speech-to-text:** offline Parakeet passes instead of `transcribe_stream` (measured above). Long hands-free dictation is committed in at most 25 s segments cut at quiet frames.
3. **Shell build system:** SwiftPM package instead of an Xcode project (no Xcode installed); tests use Swift Testing instead of XCTest (XCTest is not shipped with the Command Line Tools). `scripts/build_app.sh` assembles and signs `Sidekick.app`.
4. **Signing:** a local self-signed "Sidekick Dev" code-signing certificate (owner's choice) instead of an Apple Development identity.
5. **Extra dependencies:** `misaki[en]`, `en_core_web_sm` (Kokoro G2P), `torch` (pulled in by spaCy), `scipy` (resampling in benches), `websockets` (dev).
6. **Vocabulary word list:** FrequencyWords en_50k (CC BY-SA 4.0, see `LICENSES/`), filtered to 46,982 lowercase words.
7. **Pure Swift code** lives in `shell/Sidekick/Core/` (a separate SwiftPM target, so it can be unit tested) rather than in `Hotkeys/`, `Capture/` and `Bridge/`.

## Observations for later phases

- The 9B tends to put `[POINT]` after the sentence that names the thing. The orchestrator now attaches such a tag to the sentence whose text contains the label.
- One reply leaked tag semantics ("moves your cursor to it") and another used the walkthrough closing line for a plain question. Phase 2 evaluates `presence_penalty` 1.5 vs 0.5 and prompt wording.
- Cropping the screenshot to the frontmost window would cut image tokens (and warm-up) for apps that do not fill the screen. Not done (the doc captures the whole display); worth trying if latency matters more than context.

## Later updates (from Phases 2 to 6)

- **Screen line order:** text placed before the screenshot made the 9B's coordinates drift, so L3 now starts with the image and the `[screen]` line follows it (Phase 2). The warm prefix still ends right after the image.
- **Grounding pass:** conversational replies give coarse coordinates, so each labeled visual tag is re-asked on a fork of the conversation taken right after the image (`MLXEngine.fork`, Phase 2).
- **Talk presence_penalty:** 0.5 (`talk_presence_penalty` in `config/models.toml`, Phase 2).
- **Checkpoints:** the engine now also checkpoints the end of every prompt (multi-step tool loops and repair rounds reuse it) and keeps the end-of-L1 checkpoint pinned across marks.
- **Audio output stall:** late in the session this Mac's audio output stopped calling back (0 callbacks per second from CoreAudio). The speech pipeline now detects a stalled device within 1.5 s, finishes the reply as captions and reports an error, instead of waiting forever.
