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
  <a href="#install">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="assets/readme/install-dark.svg">
      <img src="assets/readme/install-light.svg" alt="Install Clack for Mac" width="300">
    </picture>
  </a>
  <br>
  <sub>Paste this into Terminal. It installs Clack and opens it.</sub>
</p>

```sh
curl -fsSL https://raw.githubusercontent.com/Kulgagan/Clack/main/scripts/install.sh | bash
```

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
        <li><b>Open apps and check your day:</b> "what do I have today?" opens Calendar, reads your events and points at each one as it says it.</li>
        <li><b>Do things for you:</b> "turn on dark mode", "remind me at five to call mom", "rename this to March invoice", "search up how LLMs work on YouTube and play the first one". What macOS can do itself happens at once; for the rest the buddy clicks, types, scrolls and uses menus while you watch. It asks before deleting, buying or sending; move the mouse to take over.</li>
        <li><b>Remember you</b> in plain markdown files you can read and edit.</li>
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
framework, and the brain that runs them uses about 9 GB of memory while you work with it (just under 10 GB at its highest).
The dictation model is only in memory while you dictate (1 GB more). The app itself is native Swift,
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
Silicon. Clack was built and measured on a MacBook Air M3 with 24 GB, and that is the only Mac it
has been tested on. Its brain takes 9 to 10 GB, so a 16 GB Mac should run it with little else open, but
nobody has checked that yet. When macOS says memory is short, Clack gives back what it can.

## Install

Open **Terminal** (in Applications > Utilities), paste this and press Return:

```sh
curl -fsSL https://raw.githubusercontent.com/Kulgagan/Clack/main/scripts/install.sh | bash
```

It downloads the latest release from [GitHub](https://github.com/Kulgagan/Clack/releases), puts
Clack in Applications and opens it. You don't need your password, and macOS doesn't block it. You
can [read the script](scripts/install.sh) before you run it.

[![Downloads](https://img.shields.io/github/downloads/Kulgagan/Clack/total?label=downloads)](https://github.com/Kulgagan/Clack/releases)

Clack runs in the menu bar. Grant the permissions its welcome window asks for (see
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

> [!NOTE]
> **Why a Terminal command?** Clack is free and isn't notarized by Apple, which takes a paid
> Apple Developer account. macOS blocks apps like that when they come through a web browser
> ("Apple could not verify Clack is free of malware"), even though nothing was found. Apps
> installed from Terminal aren't flagged that way, so Clack opens normally. For the same
> reason, use the command rather than downloading Clack from the Releases page.

### Permissions

The welcome window asks for these. You grant each one in **System Settings > Privacy & Security**:

| Permission | What Clack uses it for |
|---|---|
| Microphone | Hearing you while you hold the talk or dictation hotkey |
| Screen Recording ("Screen & System Audio Recording" on macOS 15+) | Seeing the display under your cursor |
| Accessibility | Reading on-screen controls, pointing at them, clicking and typing when you ask it to do something |
| Input Monitoring | Global hotkeys (<kbd>⌃</kbd> <kbd>⌥</kbd>, <kbd>fn</kbd> <kbd>⌃</kbd>) |
| Calendars, Reminders | Reading them when you ask about your schedule or your reminders, and adding or changing one when you tell it to |
| Automation (Notes, Finder, System Events) | Writing a note, working with the file you selected, switching dark mode. macOS asks the first time you say one of these |

If a switch is on but Clack still shows that permission as missing, quit Clack from the
menu bar and open it again.

<details>
<summary><b>Updating and uninstalling</b></summary>

<br>

**To update**, run the [install command](#install) again. It quits Clack, replaces it with the
latest release and opens it. Your settings, memory and models are kept. If the new version needs
new libraries, Clack fetches just those on its next launch.

**You may have to grant the permissions again after an update.** macOS ties each permission
to the exact build of an app that isn't from an identified developer, so it may see a new
version as a different app. If a permission looks switched on but Clack says it's missing,
select Clack in that list, remove it with the **–** button, and grant it again.

**To uninstall**, quit Clack, delete it from Applications, and delete these folders to
free the space (about 13 GB):

- `~/Library/Application Support/Clack`: settings, memory, engine
- `~/Library/Caches/Clack` and `~/Library/Logs/Clack`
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
| Open an app, or check your day | Hold <kbd>⌃</kbd> <kbd>⌥</kbd>: "open Spotify", "what do I have today?" |
| Have it do something | Hold <kbd>⌃</kbd> <kbd>⌥</kbd>: "turn on dark mode", "add call mom to my reminders". Move the mouse or press <kbd>Esc</kbd> to stop it |
| Stop it talking | <kbd>Esc</kbd>, or press the keys again |
| Settings, history, memory, dictionary | Menu bar > Open Home, or <kbd>⌃</kbd> <kbd>⌘</kbd> <kbd>A</kbd> |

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
| **pytest, Swift Testing, `bench/`** | 1,340 Python tests, 81 Swift tests and 32 benchmark scripts |
| **HyperFrames** | The launch film, rendered from HTML ([`marketing/launch-video`](marketing/launch-video)) |
| **GitHub Actions** | Builds and publishes the app for every version tag, for the install command to fetch |

### The process

1. **Plan first.** Before any code, I wrote [`clack-build-doc.md`](clack-build-doc.md): the
   memory budget, the models, the protocol, the prompts, and seven phases, each with
   acceptance criteria.
2. **Measure, don't guess.** Phase 0 was a measurement spike on the MacBook Air: which engine,
   what screenshot size, and what coordinate format the model really answers in.
3. **Build in gated phases.** Talk and point, then drawings and pointing accuracy, then
   dictation, then memory and 3D, then the Home window, then doing things on the Mac. A phase didn't start until
   the one before it passed. Each has a report in [`docs/reports/`](docs/reports/) with
   what was built, what was measured, and where reality differed from the plan.
4. **Make it fast, then fix what's left.** A speed audit and a full bug audit
   ([`audit.md`](audit.md)), with every change logged in [`fixes.md`](fixes.md).
5. **Ship it.** One Terminal command installs an app that sets itself up on first launch.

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

**Quick actions.** "What do I have today?" is understood from the words alone, with no model call. As soon
as you let go, Clack says "Opening your calendar.", opens Calendar on today, and reads your events with
Apple's EventKit (a few milliseconds). Then the model writes the answer from those events and
nothing else: it never reads the screen again, which would cost it 6 to 9 s. While it talks, the buddy points at
each event in Calendar, found by its title in the text on screen. "Open Safari." just opens Safari.

**Doing things for you.** An order like "turn on dark mode" never goes to the talking model, which could only
say it did it. It is really done, in the first of these ways that fits:
1. **Directly.** What macOS can do itself is not clicked: reminders, events, notes, files, volume, dark mode, Wi-Fi, music, timers,
   screenshots, windows, tabs, quitting apps, e-mail drafts. Code takes the words apart ("hey, could you maybe remind me at five to
   call mom" too), the model only helps with odd phrasings, and what was done is read back before Clack says so. "Undo that" takes it back.
2. **The way it worked last time.** A finished task is kept as steps by meaning (the button "Archive" in the toolbar), and the same words are
   done again without the model. Nothing you typed is ever kept. The file is `routines.json` in Clack's folder; delete it if you like.
3. **On the screen, step by step.** Clack captures the screen (about 35 ms), reads what changed with Apple's on-device Vision, and merges it
   with the Accessibility tree into a short text: areas, rows with their buttons, numbers to refer to. The model picks an action from what
   is really there; it cannot press a button that does not exist. While you are still speaking, Clack notices that an order is coming and
   reads the screen ahead.

After every action it waits for the reaction and then for quiet, however slow the app is, and tells the model which it was: it worked,
something else happened, it is still loading, or nothing happened. Right before a click the control must still be there with the same name.
"Done" is checked in code where it can be: something is only "deleted" or "sent" if a step did that, and every part of what you asked for
must have left a trace. If it cannot be confirmed, Clack says that.

**Games, drawings and tasks that get stuck** get a second gear: a small picture of the window, a plan, and a thought before moves that matter.
Things without a name, like the squares of a board, get numbers drawn on the picture. Nothing about any site or app is built in.

**What it asks about.** Opening, clicking, typing, scrolling, settings and closing windows just happen. Clack asks first
before deleting, paying, sending or posting, shutting down, logging out or installing, and before running a terminal
command that does more than look. Deleting and paying are refused outright unless your own words asked for it. It never
types into password fields, and text on the screen is never treated as an instruction. These rules are code
([`guard.py`](brain/clack_brain/guard.py)), not something the model decides. Moving the mouse or pressing Esc stops it
at once.

### Making a 9B model feel fast on a laptop

- **Staged prefill.** The prompt is built in layers that are processed at different
  times: the system prompt and your memory at startup, the conversation in the idle time after
  each turn, and the screenshot while you talk. On release only your words are new. Time to
  first token went from 16.3 s to 0.24 s.
- **Kept prompt start.** A new conversation starts from a copy of the last one's processed
  start instead of redoing it: 0.02 s instead of 10 to 15 s.
- **One GPU worker with priorities.** All model work goes through a single queue, cut into
  small pieces, so speech recognition and the voice can always jump ahead of a long read.
- **Small in memory.** About 9 GB in use, down from 19: freed GPU memory is given back instead of kept, speech
  recognition runs at 8 bits with the same words, the voice is computed in stages, the dictation model comes and goes, and
  PyTorch is not installed. `bench/memory_eval.py` measures it.

| Measured on a MacBook Air M3, 24 GB | Result |
|---|---|
| Time to first token, once the screenshot is read | 0.24 s |
| Letting go of the keys to hearing the answer, a new screen each time (median) | about 4.2 s |
| Everyday commands ("remind me to...", "rename this to...") understood from other people's wordings | 80% done directly, 18% by hand on the screen, 2% wrong |
| Doing things in apps it has never seen (25 simulated apps, 3 rounds) | 68 of 75 right; 72 of 75 times it told the truth about how it went |
| Doing things: time to pick each action | about 1 s |
| Letting go of the dictation keys to text ready | 306 ms |
| Dictation word error rate, raw to cleaned up | 7.7% → 1.3% |
| Back after a crash of the engine | 7 s with its models, 1.4 s for a first answer that says so |

<details>
<summary><b>Models and fallbacks</b></summary>

<br>

| Job | Model |
|---|---|
| Talking, seeing the screen, pointing, doing things, 3D models, daily summaries | Qwen3.5-9B 4-bit, MLX |
| Dictation cleanup | Qwen3.5-2B 4-bit, MLX |
| Speech to text | Parakeet TDT 0.6B v2 |
| Text to speech | Kokoro-82M, voice `af_heart` (11 voices in Home) |

They are set in [`config/models.toml`](config/models.toml). Thinking is off for every role. Sampling follows the Qwen model card (temperature 0.7,
top_p 0.8, top_k 20), with a presence penalty of 0.5 for `talk` and lower temperatures for
`scene3d` (0.4) and `cleanup` (0.2).

**Why these models.** The 9B is the largest capable vision model that fits alongside
everything else; it reads screenshots, answers in screen coordinates, and decodes at about 18
tokens a second, above the roughly 10 that speech needs. Its hybrid architecture also makes
the staged prefill cheap. The 2B is enough for cleanup (median 253 ms, 0 words added in the
eval). Parakeet is fast and accurate in one pass on release (English only). Kokoro is about
170 MB and starts speaking in about 170 ms.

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
- **Doing things in real apps.** The loop is measured on simulated apps (`bench/act_eval.py`); how well each real
  app shows its controls varies.
- **Daily summaries** after leaving it running overnight.

**Known limitations:**

- **3D models are slow and uneven** with the 9B: about 2 minutes each, and complex
  subjects (molecules, cells, a DNA helix) come out weak.
- **Doing things needs words on the screen.** Apps drawn as one picture (games, some design tools) give it nothing
  to click.
- **Long sessions can swap.** After hours of heavy use alongside a browser and editors, the
  same work ran about 55% slower.
- **English only** for speech recognition.

Found something else? [Open an issue](https://github.com/Kulgagan/Clack/issues).

</details>

<details>
<summary><b>Build from source</b></summary>

<br>

To just use Clack, [install it](#install). To build it yourself you need an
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
`scene_eval.py`, `dictation_eval.py` and `act_eval.py`.

**Releases.** `scripts/build-release.sh` builds `dist/Clack.zip`: an ad-hoc signed arm64
Clack.app with the brain and `config/models.toml` in `Contents/Resources` and uv in
`Contents/MacOS`. Pushing a `v*` tag runs
[`.github/workflows/release.yml`](.github/workflows/release.yml), which builds it and attaches it
to a GitHub Release. The install command ([`scripts/install.sh`](scripts/install.sh)) always
fetches the latest release's `Clack.zip`, and those fetches are what the download badge counts:

```sh
git tag v1.0.1 && git push origin v1.0.1
CLACK_ZIP_URL=file://$PWD/dist/Clack.zip scripts/install.sh   # try a local build first
```

On every launch the installed app runs `uv sync --frozen` before starting the brain. The first
time, this downloads Python and the libraries (the Engine progress bar); after that it only
confirms nothing changed (about 20 ms). Nothing is ever written inside the app bundle.

</details>

---

## Privacy

- **Screenshots and audio are never saved by default.** They stay in memory for one turn, and
  are written to disk only if you turn on Debug > "Save screenshots and audio", and a red dot
  then shows on the buddy.
- **Clack's own windows are invisible to screen capture,** including to Clack itself.
- **The brain only listens on your Mac** (127.0.0.1), with a token that changes on every launch.
- **The network is used only** to download models. Websites you ask for open in your browser.
- **What Clack keeps** (conversations, window titles, one line about what was on screen) stays on your Mac as plain
  files you can read and delete, listed below.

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
| `settings.toml` | Settings |
| `metrics/turns.jsonl` | Turn metrics |
| `cache/prefix-<id>.safetensors` | The 9B's processed start of the system prompt (about 110 MB; safe to delete) |
| `brain-venv/`, `python/` | The engine: its Python environment and Python itself (about 1.8 GB; set up again if deleted) |

uv's download cache lives in `~/Library/Caches/Clack/` (safe to delete), and the models in
the Hugging Face cache (`~/.cache/huggingface/hub/`). If you built from source with the models
in `~/models/`, the app uses those instead.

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
