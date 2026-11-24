# Phase 5 report: Home window, settings, polish

Date: 2026-11-23.

## What was built

**Home window.** The window itself is native (`shell/Sidekick/Home/HomeWindow.swift`, opened from the menu bar or Control+Command+A). Its UI is a page the brain serves on its localhost port (`brain/sidekick_brain/home/home.html` + `home_api.py`), so it reads conversation logs, memory files and metrics directly. Every API call needs the per-launch token. Tabs:

| Tab | Contents |
|---|---|
| History | Days, conversations and turns (you, Sidekick, what it saw, tags with snap status, interrupted marker), the day's summary. "Open 3D model" replays a saved scene in the 3D panel; "Show card" replays a card. |
| Settings | Profile with live memory status (total RAM, pressure level, free %, swap, wired limit) and the loaded models. Unload the talk model, reload models. Quality switch flow: disabled under memory pressure, shows the `sudo sysctl iogpu.wired_limit_mb=19456` guidance, the 19456 cap and how to restore (Sidekick never runs sudo). Hotkey rebinding, voice (on/off, 11 Kokoro voices, speed), captions, dictation cleanup, pointing (snap, zoom refine, element list in prompt), conversation (idle reset, turns kept, new conversation), agents (enable, quality when idle, web fetch, allowed folders, MCP servers JSON), debug (save captures, log level). |
| Memory | Editors for PROFILE.md and VOLATILE.md, the recent daily summaries. |
| Dictation | The learned dictionary: edit words and "heard as" spellings, add, remove. |
| Routines and jobs | Routines with schedule, status, failures, next run, and Run now / Pause / Resume / Delete; recent agent jobs. |
| Debug | Rolling median of release to first audio (last 20 talk turns), dictation release to insert, recent turn metrics (STT final, cached/new tokens, decode speed, points snapped, interrupted). |

**Settings apply without restart.**
- They are written to `settings.toml` immediately.
- The brain pushes shell-side settings (hotkeys, captions, the debug red dot) with `settings.update`.
- Voice changes apply to the next sentence and the log level applies at once.
- Agents, the element-list flag and MCP servers reconnect or restart the conversation as needed.
- Only a profile switch reloads models, with a visible "Loading quality model..." status.

**Quality switch.** One big LLM at a time: the 9B is unloaded before the 27B loads. The switch is refused when `kern.memorystatus_vm_pressure_level` is warn or critical. Per-request routing is only allowed at 48 GB or more (`sysinfo.per_request_routing_allowed`).

**Error states and recovery.**
- The buddy shows offline (grey) while the socket is down, error (red blink) on failures and a toast with the reason.
- Screen-capture failures point to the Screen Recording pane.
- If the brain dies, the shell restarts it once (at most 3 times a minute, then a 60 s back-off with a message pointing to `~/Library/Logs/Sidekick/brain.log`).
- The brain gets a stdin "lifeline" pipe from the app and exits when it closes, so a force-quit app never leaves an orphaned brain holding 10 GB of models.
- Ollama being down surfaces as an error on the next turn, not a crash.

## Measurements

| Check | Result |
|---|---|
| Kill the brain (`kill -9`) while the app runs | Relaunched once, socket reconnected after **1.8 s** (target 5 s). With models, they reload in the background (~30 s) with a "loading" status. |
| Force-quit the app (`kill -9`) | The brain exits (0 processes left) |
| `/home` and `/api/*` without the token | 401 |
| Settings via the Home API (captions off, talk hotkey changed, PROFILE.md edited) | Persisted to `settings.toml` and `memory/PROFILE.md`, pushed to the shell |

Two bugs were found and fixed while testing recovery:
- The socket-disconnect handler and the process-exit handler both relaunched the brain, starting two brains.
- A force-quit app left its brain running.

## Deviations

- The Home UI is HTML served by the brain inside a native window's WKWebView, not SwiftUI views (`SettingsView`). This keeps all state reads in one process and made the history, memory and metrics views simple. The menu bar keeps the native essentials: status, profile, Home, permissions, debug.
- There is no notch UI (also a non-goal in the doc's feature map).

## Manual acceptance checks (owner)

1. Change each setting in Home and confirm it applies without restarting: rebind the talk chord and use it, turn captions off, change the voice and speed.
2. Switch to Quality (close heavy apps first); confirm the "Loading quality model..." status, then switch back. Under memory pressure the button is disabled.
3. In Activity Monitor, force-quit the `python ... sidekick-brain` process; the buddy goes grey and comes back within about 2 s, then shows loading until the models are back.
