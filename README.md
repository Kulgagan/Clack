<p align="center">
  <img src="assets/Logo%20with%20wordmark%402x.png" alt="Clack" width="440">
</p>

<h3 align="center">Your cursor just got a buddy.</h3>

<p align="center">
  Hold a key and ask about anything on your screen.<br>
  Clack answers out loud and <b>points at what it's talking about</b>.<br>
  Every model runs on your Mac. Free, private, and it works offline.
</p>

<p align="center">
  <a href="https://github.com/Kulgagan/Clack/releases/latest/download/Clack.dmg">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="assets/readme/download-dark.svg">
      <img src="assets/readme/download-light.svg" alt="Download Clack for Mac" width="300">
    </picture>
  </a>
  <br>
  <sub>macOS asks you to allow it once. Or <a href="#download-and-install">install it with one Terminal command</a> and skip that.</sub>
</p>

<p align="center">
  <a href="https://github.com/Kulgagan/Clack/releases"><img src="https://img.shields.io/github/downloads/Kulgagan/Clack/total?label=downloads&color=FF5A36&labelColor=111111" alt="Downloads"></a>
  <a href="https://github.com/Kulgagan/Clack/releases/latest"><img src="https://img.shields.io/github/v/release/Kulgagan/Clack?label=release&color=FF5A36&labelColor=111111" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/macOS-14.2%2B%20%C2%B7%20Apple%20Silicon-F4EFE6?labelColor=111111" alt="macOS 14.2+ on Apple Silicon">
  <img src="https://img.shields.io/badge/runs-100%25%20on%20device-22D3A6?labelColor=111111" alt="Runs 100% on device">
</p>

<p align="center">
  <img src="assets/readme/demo.gif" alt="Clack's buddy cursor turning speech into clean text in Notes, then flying around a water cycle diagram and pointing at each stage as it explains" width="720">
</p>

<p align="center">
  <sub>From the launch film. <a href="assets/clack-launch-video.mp4">Watch it with sound (36 s)</a>.</sub>
</p>

---

## Meet Clack

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/readme/point.png" alt="The buddy cursor pointing at Precipitation in a water cycle diagram while the caption reads 'falls back as rain'">
      <p><b>Ask, and it shows you.</b><br>
      Hold <kbd>⌃</kbd> <kbd>⌥</kbd> and ask. Clack looks at your screen, explains out loud, and flies its buddy cursor to each part as it talks about it.</p>
    </td>
    <td width="50%" valign="top">
      <img src="assets/readme/dictate.png" alt="Left: the spoken words 'um move the demo to friday at ten and uh tell sam'. Right: the clean sentence 'Move the demo to Friday at ten and tell Sam.' typed into a note">
      <p><b>Talk, and it types for you.</b><br>
      Hold <kbd>fn</kbd> <kbd>⌃</kbd> in any text field. The "um"s go, the punctuation lands, and it learns your words from your corrections.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/readme/home.png" alt="Clack's Home window on beige paper, showing Settings with eight buddy colors and the hotkeys">
      <p><b>Make it yours.</b><br>
      Pick its color, rebind every hotkey, and look through history, memory and dictation in the Home window. Changes apply instantly.</p>
    </td>
    <td width="50%" valign="top">
      <p><b>And it can also:</b></p>
      <ul>
        <li><b>Draw on your screen:</b> circles, arrows, underlines and highlights in a hand-drawn style.</li>
        <li><b>Sketch a diagram</b> when there's nothing on screen to point at, and walk you through a task one step at a time.</li>
        <li><b>Build a 3D model</b> you can turn and click, then answer questions about the part you clicked.</li>
        <li><b>Draft a reply</b> straight into the app you're in: "reply saying I can make Thursday".</li>
        <li><b>Remember you</b> in plain markdown files you can read and edit.</li>
        <li><b>Run tasks</b> (opt-in): reminders, notes, calendar, routines and MCP tools, asking before it changes anything.</li>
      </ul>
    </td>
  </tr>
</table>

---

## What it is

Clack is a voice buddy for macOS that lives next to your cursor. It runs in the menu bar
with no Dock icon and stays out of the way until you hold a key.

When you do, it takes a screenshot of the display under your cursor, listens to your
question, and answers out loud. While it talks, a small buddy cursor moves to whatever
it's describing, so you never have to hunt for "the button at the top right". It can also
type for you, draft replies, draw, build 3D models, remember things about you and, if you
turn it on, do tasks on your Mac.

**Speech recognition, the language model, vision and the voice all run on your Mac.**
Your screen and your voice never leave it. After the first-launch download, Clack works
with Wi-Fi off.

## Why I built it

Clack started from HeyClicky, a screen buddy that points at things
as it talks. I loved the idea of an assistant that shows you instead of telling you, but I
wanted it without anything leaving my Mac. Something that sees everything on your screen
and hears your voice shouldn't need a server, an account or a subscription.

So the real question was whether a 24 GB MacBook Air could run all of it at once (ears,
eyes, a brain and a voice) fast enough to hold a conversation. It can. Clack is the result:
free, local, and private.

## What it runs on

| Job | Model | Size |
|---|---|---|
| Hearing you | [Parakeet TDT 0.6B v2](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v2) (NVIDIA) | 2.5 GB |
| Seeing the screen, thinking, pointing | [Qwen3.5-9B](https://huggingface.co/mlx-community/Qwen3.5-9B-4bit), 4-bit | 6.0 GB |
| Cleaning up dictation | [Qwen3.5-2B](https://huggingface.co/mlx-community/Qwen3.5-2B-4bit), 4-bit | 1.8 GB |
| Speaking | [Kokoro-82M](https://huggingface.co/mlx-community/Kokoro-82M-bf16) | 0.4 GB |

All four run on the Apple GPU through Apple's [MLX](https://github.com/ml-explore/mlx)
framework, and together they use about 10 to 12 GB of memory. The app itself is native Swift,
and the "brain" that runs the models is Python. Clack sets all of it up on its own, so you
don't need Python, Homebrew or anything else installed.

## Hardware requirements

| | Needs |
|---|---|
| **Mac** | Apple Silicon (M1 or later) |
| **macOS** | 14.2 (Sonoma) or later |
| **Memory** | 16 GB minimum, 24 GB recommended |
| **Free disk** | About 13 GB for the engine and models |
| **Internet** | Only for the first launch (about 11 GB to download) |

Intel Macs, Windows and Linux are not supported: the models run on MLX, which needs Apple
Silicon. Clack was built and measured on a MacBook Air M3 with 24 GB. On 16 GB it works,
but it's tight next to a browser and other big apps.

## Download and install

**Easiest: one command.** Open Terminal (Applications > Utilities), paste this and press Return:

```sh
curl -fsSL https://raw.githubusercontent.com/Kulgagan/Clack/main/scripts/install.sh | bash
```

It downloads the latest `Clack.dmg` from [Releases](https://github.com/Kulgagan/Clack/releases),
puts Clack in Applications and opens it. You don't get macOS's "Apple could not verify Clack"
block ([why](#why-macos-blocks-the-disk-image)), and you don't need your password. You can
[read the script](scripts/install.sh) first. To update later, run the same command again.

**Or download the disk image:**
**[Clack.dmg](https://github.com/Kulgagan/Clack/releases/latest/download/Clack.dmg)** (always
the latest release).

1. Open `Clack.dmg` and drag **Clack** onto the **Applications** folder.
2. Open Clack from Applications. The first time, macOS blocks it and you have to allow it in
   System Settings (see [Why macOS blocks the disk image](#why-macos-blocks-the-disk-image) below).

[![Downloads](https://img.shields.io/github/downloads/Kulgagan/Clack/total?label=downloads)](https://github.com/Kulgagan/Clack/releases)

Either way, Clack runs in the menu bar. Grant the permissions its welcome window asks for (see
[Permissions](#permissions)). Meanwhile the window shows Clack getting ready, with a progress
bar for each part:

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

### Why macOS blocks the disk image

If you installed with the Terminal command, skip this.

Clack is free and isn't notarized by Apple (that needs a paid Apple Developer ID). macOS blocks
any app like that if it came through a web browser, and the first time you open it, it says
**"Apple could not verify “Clack” is free of malware that may harm your Mac or compromise your
privacy."** This doesn't mean anything was found. It means Apple hasn't checked this app. To
open it:

1. Click **Done** (not Move to Trash).
2. Open **System Settings > Privacy & Security** and scroll down to the **Security** section.
3. Next to "“Clack” was blocked to protect your Mac", click **Open Anyway**. Confirm with your
   password or Touch ID, then click **Open Anyway** again if macOS asks.

You only need to do this once for each version you install. On macOS 15 and later,
right-clicking the app and choosing Open no longer gets you past the block.

If you'd rather skip all that, or if macOS says **"Clack is damaged and can't be opened"**,
run the [Terminal command](#download-and-install) instead. It works even if you already
downloaded the disk image. Or clear the browser's download flag from the copy you have and open
it again:

```sh
xattr -dr com.apple.quarantine /Applications/Clack.app
```

### Permissions

The welcome window asks for these. You grant each one in **System Settings > Privacy & Security**:

| Permission | What Clack uses it for |
|---|---|
| Microphone | Hearing you while you hold the talk or dictation hotkey |
| Screen Recording ("Screen & System Audio Recording" on macOS 15+) | Seeing the display under your cursor |
| Accessibility | Reading on-screen controls, pointing at them, typing into the focused field |
| Input Monitoring | Global hotkeys (<kbd>⌃</kbd> <kbd>⌥</kbd>, <kbd>fn</kbd> <kbd>⌃</kbd>) |
| Automation | Only if you turn on agents: Reminders, Notes and Calendar |

If a switch is on but Clack still shows that permission as missing, quit Clack from the
menu bar and open it again.

<details>
<summary><b>Updating and uninstalling</b></summary>

<br>

**To update**, run the [install command](#download-and-install) again. It quits Clack, replaces
it with the latest release and opens it. Or quit Clack from the menu bar, download the new
`Clack.dmg`, and drag Clack to Applications, replacing the old copy. Your settings, memory and
models are kept. If the new version needs new libraries, Clack fetches just those on its next
launch.

**You may have to grant the permissions again after an update.** macOS ties each permission
to the exact build of an app that isn't from an identified developer, so it may see a new
version as a different app. If a permission looks switched on but Clack says it's missing,
select Clack in that list, remove it with the **–** button, and grant it again.

**To uninstall**, quit Clack, delete it from Applications, and delete these folders to
free the space (about 13 GB):

- `~/Library/Application Support/Clack`: settings, memory, engine
- `~/Library/Caches/Clack`
- the `models--mlx-community--*` folders in `~/.cache/huggingface/hub`: the models

</details>

## Using it

| Do | How |
|---|---|
| Ask about the screen | Hold <kbd>⌃</kbd> <kbd>⌥</kbd>, talk, let go |
| Point at or circle something while asking | Move the mouse around it while you hold the keys |
| Type a question instead | Double-tap <kbd>⌃</kbd> |
| Dictate into any text field | Hold <kbd>fn</kbd> <kbd>⌃</kbd>; double-tap it for hands-free |
| Draft a reply into the focused field | Hold <kbd>⌃</kbd> <kbd>⌥</kbd>: "reply saying I can make Thursday" |
| Stop it talking | <kbd>Esc</kbd>, or press the keys again |
| Settings, history, memory, dictionary, routines | Menu bar > Open Home, or <kbd>⌃</kbd> <kbd>⌘</kbd> <kbd>A</kbd> |
| Agents (off by default) | Home > Settings > Agents, then "add a reminder to..." |

Every hotkey can be rebound in Home > Settings.

---

## How I built it

### The tools

| Tool | What it did |
|---|---|
| **Claude Code** | Built it with me, phase by phase, against the build doc |
| **Swift, AppKit, SwiftPM** | The menu bar app, overlays and Home window, built with only the Command Line Tools (no Xcode) |
| **ScreenCaptureKit, Accessibility, CGEventTap, AVAudioEngine** | Seeing the screen, reading on-screen controls, global hotkeys, the microphone |
| **Python 3.12, FastAPI, uv** | The brain, its local WebSocket server, and its packaging |
| **MLX, mlx-lm, mlx-vlm, parakeet-mlx, mlx-audio** | Every model, on the Apple GPU |
| **WebKit, rough.js, Three.js** | Hand-drawn marks, diagrams, the 3D panel and the Home UI |
| **pytest, Swift Testing, `bench/`** | 332 Python tests, 44 Swift tests and 14 benchmark scripts |
| **HyperFrames** | The launch film, rendered from HTML ([`marketing/launch-video`](marketing/launch-video)) |
| **GitHub Actions** | Builds and publishes `Clack.dmg` for every version tag |

### The process

1. **Plan first.** Before any code, I wrote [`clack-build-doc.md`](clack-build-doc.md): the
   memory budget, the models, the protocol, the prompts, and seven phases, each with
   acceptance criteria.
2. **Measure, don't guess.** Phase 0 was a measurement spike on the MacBook Air: which engine,
   what screenshot size, and what coordinate format the model really answers in.
3. **Build in gated phases.** Talk and point, then drawings and pointing accuracy, then
   dictation, then memory and 3D, then the Home window, then agents. A phase didn't start until
   the one before it passed. Each has a report in [`docs/reports/`](docs/reports/) with
   what was built, what was measured, and where reality differed from the plan.
4. **Make it fast, then fix what's left.** A speed audit and a full bug audit
   ([`audit.md`](audit.md)), with every change logged in [`fixes.md`](fixes.md).
5. **Ship it.** A DMG that sets itself up on first launch, so nobody needs a terminal.

### How it fits together

```mermaid
flowchart TB
    you(["You hold ⌃⌥ and talk"])

    subgraph shell["Clack.app (Swift)"]
        direction LR
        mic["Microphone"] ~~~ cap["Screenshot of the display<br/>under your cursor"] ~~~ ax["On-screen controls<br/>(Accessibility)"]
    end

    subgraph brain["Brain (Python + MLX, on the GPU)"]
        direction LR
        stt["Parakeet<br/>speech to text"] --> llm["Qwen3.5-9B<br/>reads the screenshot<br/>and your question"] --> parse["Tag parser"]
        parse --> tts["Kokoro<br/>text to speech"]
        parse --> ground["Grounding<br/>and snapping"]
    end

    subgraph out["On your screen"]
        direction LR
        voice["Voice and captions"] ~~~ buddy["Buddy cursor,<br/>circles, arrows"] ~~~ panels["Diagrams and<br/>3D models"] ~~~ typed["Text typed<br/>into your app"]
    end

    you --> shell
    shell -- "localhost WebSocket" --> brain
    brain -- "audio and overlay commands" --> out
```

Clack is two processes. The **shell** is a native Swift app: it owns the hotkeys, the
microphone, screen capture, the Accessibility API, and every overlay you see. The **brain**
is a Python process that runs the models. They talk over a single WebSocket on
`127.0.0.1`, protected by a token that changes on every launch.

The model never controls your screen directly. It writes its answer as plain text with
small invisible tags in it, like `[POINT:x,y:Export button]` or `[TYPE]...[/TYPE]`. The brain
splits that stream as it arrives: the words go to the voice, and each tag becomes a command
for the shell (move the buddy, draw a circle, open a diagram, type a draft).

### How the main features work

**Talking and pointing.** The screenshot is read *while you are still talking*, so when you
let go only your words are left to process. The model answers on a 0 to 1000 grid, and
each point is then refined in the background: a second, more precise pass re-asks the model
for the exact spot, the result is snapped to the nearest real button or line of text read
through the Accessibility API, and a close-up zoom re-aims it when nothing matches. The reply
is spoken sentence by sentence, so the first sentence plays while the next is still being
generated.

**Drawing and diagrams.** Circles, arrows, underlines and highlights are drawn with rough.js
in a transparent window over your screen. When you ask for a diagram, the model only names
the boxes and how they connect; Clack lays it out itself, so it never depends on the model
getting coordinates right. Walkthroughs give you one step at a time and wait for you.

**Dictation.** Parakeet transcribes the whole clip the moment you let go (about 0.25 s). The
small 2B model removes fillers and fixes punctuation, and guards throw its output away if it
changes your meaning, falling back to exactly what you said. The text goes into the focused
field through Accessibility, or by a paste that puts your clipboard back afterwards. If you
fix a word right after, Clack notices and learns it.

**Drafting.** Ask for a reply or a message and the model puts it in a `[TYPE]` block,
which is typed into the app you're in instead of read aloud.

**Memory.** What you ask it to remember goes into `PROFILE.md` (lasting) and `VOLATILE.md`
(what you're working on now), plain markdown in Application Support. It also keeps a short
log of what was on screen and writes a summary of each day.

**3D models.** For physical things, the model writes a small JSON scene (shapes, colors,
labeled parts). Clack checks it, gives the model one chance to repair any errors, and shows it
with Three.js. Click a part and Clack answers about that part.

**Agents (opt-in).** A local tool loop with jobs, routines, MCP connectors and Apple's
Reminders, Notes and Calendar. Anything that changes something asks first (you can answer
out loud), and sending, deleting or buying asks every time. Drive mode can click and type for
you, and stops the moment you move the mouse.

### Making a 9B model feel fast on a laptop

- **Staged prefill.** The prompt is built in layers that are processed at different
  times: the system prompt and your memory at startup, the conversation in the idle time after
  each turn, and the screenshot while you talk. On release only your words are new. Time to
  first token went from 16.3 s to 0.24 s.
- **Kept prompt start.** A new conversation starts from a copy of the last one's processed
  start instead of redoing it: 0.02 s instead of 10 to 15 s.
- **One GPU worker with priorities.** All model work goes through a single queue, cut into
  small pieces, so speech recognition and the voice can always jump ahead of a long read.
- **One big model at a time.** The whole Balanced set fits in about 10 to 12 GB of the
  18 GB macOS lets the GPU use on a 24 GB Mac, which leaves room for your apps.

| Measured on a MacBook Air M3, 24 GB | Result |
|---|---|
| Time to first token, once the screenshot is read | 0.24 s |
| Letting go of the keys to hearing the answer (median) | about 2.8 s |
| Letting go of the dictation keys to text ready | 381 ms |
| Dictation word error rate, raw to cleaned up | 7.7% → 1.3% |
| Brain recovery after a crash | 1.8 s |

<details>
<summary><b>Models, profiles and fallbacks</b></summary>

<br>

Each job ("role") is pinned to one model by the active profile in
[`config/models.toml`](config/models.toml). You switch profiles in Home > Settings.

| Role | What it does | Balanced (default) | Quality (opt-in) |
|---|---|---|---|
| `talk` | Voice answers, screen vision, pointing and drawing tags, drafting | Qwen3.5-9B 4-bit, MLX | Qwen3.8-27B Q4_K_M, Ollama |
| `scene3d` | 3D scene generation | Qwen3.5-9B | Qwen3.8-27B |
| `summary` | Daily summaries | Qwen3.5-9B | Qwen3.8-27B |
| `agent` | Agent tool loop | Qwen3.5-9B | Qwen3.8-27B |
| `cleanup` | Dictation cleanup | Qwen3.5-2B 4-bit, MLX | same |
| Speech to text | | Parakeet TDT 0.6B v2 | same |
| Text to speech | | Kokoro-82M, voice `af_heart` (11 voices in Home) | same |

Thinking is off for every role. Sampling follows the Qwen model card (temperature 0.7,
top_p 0.8, top_k 20), with a presence penalty of 0.5 for `talk` and lower temperatures for
`scene3d` (0.4) and `cleanup` (0.2).

**Why these models.** The 9B is the largest capable vision model that fits alongside
everything else; it reads screenshots, answers in screen coordinates, and decodes at about 18
tokens a second, above the roughly 10 that speech needs. Its hybrid architecture also makes
the staged prefill cheap. The 2B is enough for cleanup (median 253 ms, 0 words added in the
eval). Parakeet is fast and accurate in one pass on release (English only). Kokoro is about
170 MB and starts speaking in about 170 ms.

**The Quality profile** swaps the 9B for Qwen3.8-27B through Ollama. On 24 GB it causes
memory pressure and reads prompts too slowly for voice, so it stays opt-in, and switching is
refused under memory pressure.

**Fallbacks within a turn:**

| Step | First | Then |
|---|---|---|
| Pointing | The grounding pass's precise point | The reply's own guess; either is snapped to the best Accessibility element or line of text, and a close-up zoom re-aims it if nothing matches |
| Dictation cleanup | 2B cleanup (4+ words) | The raw transcript, if cleanup times out after 1.2 s, errors or fails the guards |
| Text insertion | Accessibility (set the text and verify it) | Paste with layout-aware Cmd+V, restoring the clipboard after 250 ms |
| 3D scene | First generation | One repair round with the validation errors, then "I couldn't build that model" |

</details>

<details>
<summary><b>Status and known limitations</b></summary>

<br>

Every phase of the build doc (0 to 6) is implemented, and each has a report in
[`docs/reports/`](docs/reports/). Personas (phase 6b, optional) were not started.

**Not yet verified on real use** (each phase report lists its own checks):

- **Pointing on real apps.** Pointing numbers so far come from synthetic screens. Capture
  real samples with Debug > "Capture eval sample", then run `bench/make_pointing_set.py` and
  `bench/pointing_eval.py`. Dense, small-text settings screens are the known weak spot.
- **Dictation with a real voice** across Notes, Safari, Chrome, Slack, VS Code and Terminal.
- **Agents against real apps**, including drive mode's mouse-move kill switch.
- **Daily summaries** after leaving it running overnight.

**Known limitations:**

- **3D models are slow and uneven** with the 9B: about 2 minutes each, and complex
  subjects (molecules, cells, a DNA helix) come out weak.
- **The Quality profile (27B) is not practical on 24 GB**, and Ollama limits it to a
  4,096-token context unless you set `OLLAMA_CONTEXT_LENGTH`.
- **Long sessions can swap.** After hours of heavy use alongside a browser and editors, the
  same work ran about 55% slower.
- **English only** for speech recognition.

Found something else? [Open an issue](https://github.com/Kulgagan/Clack/issues).

</details>

<details>
<summary><b>Build from source</b></summary>

<br>

To just use Clack, [download it](#download-and-install). To build it yourself you need an
Apple Silicon Mac on macOS 14.2+, [uv](https://docs.astral.sh/uv/) (`brew install uv`), the
Xcode Command Line Tools (full Xcode is not needed) and about 12 GB of disk.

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

# 4. Build and open the app
shell/scripts/build_app.sh          # -> build/Clack.app
open build/Clack.app
```

The app starts the brain itself. Its log is `~/Library/Logs/Clack/brain.log`.

**Development:**

```sh
# Run the brain in a terminal (restart it to pick up your edits)
cd brain && uv run clack-brain --port 8765 --token dev

# Point the app at it
CLACK_BRAIN_URL=ws://127.0.0.1:8765/ws CLACK_BRAIN_TOKEN=dev build/Clack.app/Contents/MacOS/Clack

# Drive the brain without the app (synthetic screen + Kokoro-spoken questions)
uv run --project brain python bench/fake_shell.py --turns 4

# Tests
cd brain && uv run pytest              # Python unit tests + protocol fixtures
cd shell && swift test                 # Swift Testing
uv run --project brain python protocol/gen_fixtures.py   # after changing protocol.py
```

**Benchmarks** (each writes to `bench/results/`): `ttft.py` (time to first token),
`coords_calibration.py`, `stt_tts_bench.py`, `pointing_eval.py`, `explain_pointing_eval.py`,
`scene_eval.py`, `dictation_eval.py` and `agent_smoke.py`.

**Releases.** `scripts/build-dmg.sh` builds `dist/Clack.dmg`: an ad-hoc signed arm64 app with
the brain and `config/models.toml` in `Contents/Resources` and uv in `Contents/MacOS`. Pushing a
`v*` tag runs [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds the
DMG and attaches it to a GitHub Release:

```sh
git tag v1.0.0 && git push origin v1.0.0
```

On every launch the downloaded app runs `uv sync --frozen` before starting the brain. The first
time, this downloads Python and the libraries (the Engine progress bar); after that it only
confirms nothing changed (about 20 ms). Nothing is ever written inside the app bundle.

**Quality profile (optional).** Install [Ollama](https://ollama.com), `ollama pull qwen3.8:27b`,
and run `OLLAMA_CONTEXT_LENGTH=16384 ollama serve`, then pick Quality in Home > Settings. Expect
it to use 15 to 19 GB. A smaller IQ3_M GGUF served by `llama-server` (`runtime = "managed"` in
`config/models.toml`) may fit 24 GB better but hasn't been benchmarked. Clack never runs `sudo`;
Home > Settings shows how to raise the GPU memory limit yourself if you want to.

</details>

---

## Privacy

- **Nothing is saved by default.** Screenshots and audio stay in memory for one turn. They
  are written to disk only if you turn on Debug > "Save screenshots and audio", and a red dot
  then shows on the buddy.
- **Clack's own windows are invisible to screen capture,** including to Clack itself.
- **The brain only listens on your Mac** (127.0.0.1), with a token that changes on every launch.
- **The network is used only** to download models and, if you enable agents, for their web
  fetch tool or MCP servers.

<details>
<summary><b>What Clack keeps on disk</b></summary>

<br>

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
| `cache/prefix-<id>.safetensors` | The 9B's processed start of the system prompt (about 110 MB; safe to delete) |
| `brain-venv/`, `python/` | The engine: its Python environment and Python itself (about 1.8 GB; set up again if deleted) |

uv's download cache lives in `~/Library/Caches/Clack/` (safe to delete), and the models in
the Hugging Face cache (`~/.cache/huggingface/hub/`). If you built from source with the models
in `~/models/`, the app uses those instead. Agent jobs work in `~/Clack/Jobs/<job_id>/`.

</details>

---

## Licenses and credits

Third-party notices (Three.js, rough.js, the Caveat font, FrequencyWords, uv) are in
[`LICENSES/`](LICENSES/).

Clack runs [Qwen](https://huggingface.co/Qwen) models by Alibaba, NVIDIA's
[Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) and
[Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through Apple's
[MLX](https://github.com/ml-explore/mlx), using the community conversions from
[mlx-community](https://huggingface.co/mlx-community). Inspired by HeyClicky.
