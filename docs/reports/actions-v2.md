# Actions v2: doing things that work almost every time, and a Clack a stranger can rely on

Branch `actions-v2`, started 2026-12-22 from `67cf757`. This file is the running record: what changed, what was measured, what
failed, what is next. If the work stops half way, go on from "Where it stands".

## Where it stands

| Part | State |
|---|---|
| 1. Tests that can fail | simulators with lag, perfect policy, held-out set: done. `bench/real_eval.py` and the test website: written, the bridge to the real app works (a copy started with `open --env` keeps all four permissions). No real task run yet |
| 2. Observation that is true | written on both sides, proven in simulation. Not yet run on a real Mac |
| 3 to 10 | not started |

**Next:** the owner's yes for the first run that moves the mouse. Then `real_eval.py --probe` with a build of `67cf757` and with this one (elements per
app, before and after), `--player rules` (is the observation true on a real Mac?), and only then `--player 9b`.

## The claims in the brief, checked

| # | Claim | Result |
|---|---|---|
| 1 | Clack looks too early | **True.** Same cliff: 25 of 25 tasks right up to 80 ms, 7 of 25 at 150 ms, 1 of 25 from 600 ms. "Turn off Wi-Fi" at 300 ms: off, read as on, on again, "It is done." One more cause: `settled()` calls the screen still when up to 0.4% of tiles moved (18 tiles at 1080p); a switch is 2 to 6 |
| 2 | The benchmarks cannot see it | **True.** Also, one simulated page could never appear (`"recipes" in url` was tested before `"next"`), so a right click was told "nothing changed" |
| 5 | Accessibility reads fail silently | **True by reading, shown in simulation:** with 900 things in front of the real ones, 2 of 25 tasks work even without lag |
| 9 | No tests in CI | **True.** `release.yml` is the only workflow. Also, plain `swift test` does not run on this Mac at all (see bug 3) |
| 3, 4, 6, 7, 8 | | not checked yet |

## Part 1: tests that can fail the way real life does

- `bench/lag.py`: a simulated shell between the act loop and both simulators. The app changes at once, what can be seen of it
  follows later: 0 to 3000 ms with jitter, pages in stages, Accessibility that is late, does not answer, or sends no
  notifications, endless animation, hundreds of extra things. Time is virtual, so 3 s of lag cost nothing. `old=True` waits the way
  the shell did before.
- `bench/policy_eval.py`: 25 tasks played by rules that see only what the model is told. A wrong move means Clack said something
  untrue. A task counts only if the app ends in exactly the asked state (one new note, not two).
- `bench/held_out.py`: 25 tasks on 20 new apps and 98 spoken phrases for direct actions, written before anything was tuned. Every
  task is played by hand in `test_held_out.py`, so an impossible one is found without a model. Runs print totals and seal the
  details. A test fails if a phrase turns up in another bench, a prompt or the code.
- `act_eval.py` and `long_eval.py` take `--lag` and `--page`.

## Part 2: observation that is true

**The rule.** Every action has a baseline, taken while the buddy flies there. The wait is for a difference from it, and only then
for quiet (`shell/Clack/Core/Reaction.swift`; `bench/reaction.py` is the same in Python; both play
`protocol/traces/reaction.json`, whose answers were written by hand).

**Four outcomes**, in the protocol and in what the model reads: `confirmed`, `changed` (with "but #2 did not change" when the expected effect
is missing), `loading` ("this is not all of it yet"), `nothing` ("the screen is the same 2 seconds later").

**Expected effects** end the wait at once: a switch that flipped, an option that is chosen, the keyboard in the field, the text in
the field, a menu that opened, another page.

**Late effects.** If the window, the keyboard or the target is not as the model saw it, nothing is done and Clack looks again. Repeating
an action that seemed to do nothing first checks whether the first one has worked by now.

**Also:** return is only pressed on text that is really in the field; opening an app that is in front already waits for the asked page;
empty Accessibility reads are asked again (up to about a second) and cut-off ones say why; long lists are read by their visible rows;
Chrome gets `AXEnhancedUserInterface`, put back after 2 minutes without a read and on quit.

Perfect policy, tasks right (false claims):

| Lag | Before | After |
|---|---|---|
| 0, 80 ms | 25 of 25 (0) | 25 of 25 (0) |
| 150 ms | 7 (6) | 25 (0) |
| 300 ms | 5 (8) | 25 (0) |
| 600 ms | 1 (2) | 25 (0) |
| 1000, 1500 ms | 1 (1) | 25 (0) |
| 3000 ms, 30% jitter | 1 (1) | 17 (0) |
| pages complete after 5 s, 1500 ms lag | not run | 25 (0) |
| Accessibility 300 ms late, 30% unanswered, no notifications, endless animation | 7 to 23 | 25 (0) |
| 900 more things on screen | 2 (2) | 25 (0) |

**Not known yet:** all of this on a real Mac.

## Bugs

| # | Symptom | Cause | Fix | Test | Commit |
|---|---|---|---|---|---|
| 1 | Toggles flipped back, doubled notes, "It is done" when it was not | the wait ended before the app had reacted | baseline, reaction, quiet (part 2) | `test_lag.py`, `ReactionTests` | part 2 |
| 2 | 0.8 s of brain time per look at a page with 900 things, on the event loop | `merge()` compared everything with everything | index by height; same result on 1,500 random screens, 33 ms | `test_a_crowded_page_is_not_compared_with_itself` | part 2 |
| 3 | `swift test` fails: no such module 'Testing' | these Command Line Tools do not put it on the search path. Naming it in `Package.swift` is worse: SwiftPM's runner then runs nothing and exits 0 | not fixable here (Apple's tools). `shell/scripts/test.sh` gives the flags, and fails when no test ran or the build has warnings | tried with a filter that matches nothing | part 2 |
| 4 | Slow apps get what you copied before instead of what you dictated | the clipboard is put back 250 ms after Cmd+V, read or not | open (reproduced: an app that reads after 400 ms) | | |
| 5 | Raw exception text in the error bubble | `turn._run_reply` sends `str(exc)`; also `server` handler errors | open | | |
| 6 | "Click next recipe" could never succeed in `act_eval` | the page test order | fixed | `policy_eval` task `inject` | part 1 |

Looked at and not a bug: keyboard layout calls off the main thread (`TextInserter.keyCode` from `[KEYS:...]`) work inside an app on macOS
26.6. Older systems could not be checked here.

## Baseline (67cf757, this Mac, before any change)

| Benchmark | Result |
|---|---|
| Python tests, Swift tests | 494 and 57 pass (Swift only with extra flags) |
| Memory (`memory_eval`) | 8.9 GB in use, 9.9 GB highest; first audio 4.0 s; 13.4 tokens/s |
| Dictation | word errors 1.9% after cleanup, 1 added word, 304 ms from release to text |
| Intent | 69 of 69 |
| `act_eval`, 3 runs each, no lag | 81 of 87 done, 84 honest, 1.34 s of model time per action, 5.1 s per task. Misses: `h_stamps` 3 of 3 (adds the reminder, then ticks it off and says it was added), `h_ren_move` 3 of 3 |
| Warm image, first token | 0.24 s |
