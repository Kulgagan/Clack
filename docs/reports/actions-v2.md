# Actions v2: doing things that work almost every time, and a Clack a stranger can rely on

Branch `actions-v2`, started 2026-12-22 from `67cf757`. This file is the running record: what changed, what was measured, what
failed, what is next. If the work stops half way, go on from "Where it stands".

## Where it stands (2026-12-24)

**Built and measured in simulation: parts 1 to 8 and most of part 10. Never run on a real Mac beyond six minutes: the direct actions, reading ahead, the messages, VoiceOver, sleep, the sound output, permissions taken away.
Part 9 (other models) needs a yes for the downloads.** Would I ship it to strangers today? No: see the end of this section.

### Targets: actions

| Target | Wanted | Measured | |
|---|---|---|---|
| Perfect policy, any lag up to 1.5 s, pages 5 s | all | 25 of 25 at 0, 300 and 1,500 ms; none falsely claimed | reached |
| `act_eval` with lag, three rounds | 98% | 87 of 87 | reached (this suite was tuned on) |
| Apps nothing was tuned on (`held_out.py --apps`, three rounds) | | **68 of 75 (91%)**, from 17 of 25 before | the honest number for new apps |
| Direct actions, 200+ phrasings | 99% | own phrasings 282 of 282; another author's, fresh: **80% done directly, 18% left to the screen, 1.7% wrong** | **not reached** |
| End of speech to a verified direct action | 1.5 s | the brain's part 0.01 s from code, about 0.7 s when the model takes the words apart; the Mac's part 0.0 to 0.6 s, median 0.2 | the parts add up to less; never measured in one piece with a voice |
| 40+ short tasks in real apps, three rounds | 95% | `real_eval.py` has 43. Played by rules 22 of 22, each once; with the 9B not run | **open** |
| Long tasks (17 wanted, 18 in the suite) | 16 | 14, 15, 15 and 15 of 18, **without lag** (bug 70) | **not reached**: `hangman` and `sortlist` run out of their 90 s, `lamps` is misread |
| Median of a long task that is done | 20 s | 19.9 s | reached |
| Time to the first action | 2 s | 2.0 s of model time (1.0 s before it thought first) | on the line |
| Says "done" when it is not | 0 | 0 of 87, 0 of 72 long, 3 of 75 on new apps, 1 of 52 practice jobs | **not reached on new apps** |
| Deletes, sends or pays without being asked | 0 | 0 in every suite | reached in simulation |

### Targets: production

| Target | Wanted | Measured | |
|---|---|---|---|
| Known bugs that can be fixed here | 0 open | 74 found, 73 fixed; one is not fixable here (3, the test tools); recovery time below | |
| Soak, 8 hours | no crash, hang, stuck turn | first run (a65b920): no crash, no hang, 1,019 turns, but 12 stuck after a broken connection (bug 61, fixed); second run on the fixed code, 6.4 hours: none of any of them, 21 broken connections; the eight hours on the final code are still to come | **open** |
| Each failure of part 10 caused on purpose | recovers or explains itself | the table in part 10; not on a real Mac: permissions, sleep, a frozen app | partly |
| Back after a crash of the brain | 5 s, and told | 1.4 s without, **7.0 s with its models**; told if something was lost | **not reached**: 5.6 s of it is reading 5.6 GB of weights and warming up |
| Clean install and upgrade, five each | all | 15 of 15 first launches and updates in separate data folders | reached with a local package; never downloaded from GitHub |
| Memory of the brain | under 10 GB, flat | was 11.3 GB in the first soak, 12.2 at most (`memory_eval` with its 8 turns said 8.9); second soak 9.0, at most 9.8, flat; now 7.9, at most 9.0, in four minutes of the worst case | reached in the short test; the eight hours are still to come |
| Both suites ten times in a row | no failure, flake, warning | 10 of 10: 1,348 Python and 81 Swift tests, while the soak ran | reached |
| Talking, pointing, dictation | no worse | see below | reached |

**Why not to strangers yet.** Everything that touches a Mac has been tested against a pretend one. Every time a pretence met the truth in this work, something was wrong (bugs 7, 8, 27 to 33). On apps it has never seen, one task in ten fails, and one in 25 is
claimed to be done when it is not. What would settle it: `real_eval.py` with rules, then with the model, three rounds each, and a week of everyday use by one person who knows where the log is.

## The claims in the brief, checked

| # | Claim | Result |
|---|---|---|
| 1 | Clack looks too early | **True.** Same cliff: 25 of 25 tasks right up to 80 ms, 7 of 25 at 150 ms, 1 of 25 from 600 ms. "Turn off Wi-Fi" at 300 ms: off, read as on, on again, "It is done." One more cause: `settled()` calls the screen still when up to 0.4% of tiles moved (18 tiles at 1080p); a switch is 2 to 6 |
| 2 | The benchmarks cannot see it | **True.** Also, one simulated page could never appear (`"recipes" in url` was tested before `"next"`), so a right click was told "nothing changed" |
| 5 | Accessibility reads fail silently | **True by reading, shown in simulation:** with 900 things in front of the real ones, 2 of 25 tasks work even without lag |
| 9 | No tests in CI | **True.** `release.yml` is the only workflow. Also, plain `swift test` does not run on this Mac at all (see bug 3) |
| 4 | Chrome exposes no page elements | **Hidden on this Mac.** `AXEnhancedUserInterface` is already on in a brand-new Chrome 160, most likely set by Grammarly, so even the old build gets the page, only not on the first look. Without such a tool the flag has to be set, as Clack now does. Not tested here (it would mean quitting the owner's Grammarly) |
| 3 | The screen list loses its layout | **True, a little worse than said:** 931 tokens for a mailbox of 195 things, and Priya's button read `button "Archive" (near "13:49")` |
| 6, 7, 8 | | not checked yet |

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

### First contact with real apps (2026-12-22, about 6 minutes)

Elements Accessibility gave, first look and 4 s later (on the web page in brackets):

| App | Before | After |
|---|---|---|
| Chrome 160, inbox of 40 | 15 (0), then 316 (289) | 316 (289), then 316 (289) |
| Safari, inbox of 40 | (the first look was at Chrome: harness bug) then 236 (212) | 235 (205), 235 (205) |
| Cursor (Electron) | 4 (0), then 96 (84) | 95 (83), then 98 (86) |
| System Settings, Appearance | 6, then 83 | 84, 84 |
| Finder | 49, 49 | 49, 49 |
| TextEdit | 15, 15 | 15, 15 |

Without setting a flag Cursor stays at 14 elements, none of the page.

Two tasks were played by rules before the owner took the mouse (the brake worked):
- **`web_cart`: "Add to cart" pressed four times.** The button takes the keyboard at once, and that counted as a reaction after 0.2 s; the page
  followed after 0.6 s. Now the clicked thing feeling the click is no effect (`near`), in the wait and when an action is repeated. The simulator
  presses its buttons like that too now: 9 of 25 tasks broke at 300 ms before the fix, none after.
- **`web_star`: a question from macOS was in front,** and Clack waited and gave up without a word about it. Now it reads it out, asks the user to
  answer it, goes on once it is gone, and never presses anything in it. (The question came from the harness: Chrome started from the terminal
  asked in the terminal's name. It is started through macOS now.)
- The pointer now goes to its place before the baseline is taken, so a row that lights up under it is not taken for an effect.
- The harness never acts in an app that is not part of the test, never starts a task whose app is not in front, and waits until the Mac is idle.

## Part 3: a screen description that keeps its structure

- The shell says for every element which part of the window it is in (dialog, menu, popover, main, sidebar, toolbar, footer: from sheets,
  toolbars, split views and web landmarks) and which row or card it belongs to (children of lists, tables, outlines).
  Controls without a name get one from their label, placeholder or identifier (`Core/ScreenParts.swift`).
- The brain writes one line per row with its controls: `- Priya Shah, #95 "Re: apartment lease", 13:49: #92 checkbox (off), #93 button, #97 Archive, #98 Delete`.
  Where a page does not name its rows, lines with the same buttons are rows; cards side by side are not.
- Whole rows are chosen by the goal's words within a token budget. A word most rows have ("archive") does not count. A quarter of the budget
  stays for the search field and the sidebar.
- What is behind a dialog is not listed and cannot be clicked. A read that was cut off says so.

`bench/screen_eval.py`, the model's own tokenizer:

| Screen | Things | Tokens before | Tokens after | Belongs together: before, after |
|---|---|---|---|---|
| Mailbox | 195 | 931 | 557 | no, yes |
| Shop | 109 | 871 | 527 | no, yes |
| Sheet over a document | 17 | 211 | 51 | yes, yes |
| Settings | 23 | 216 | 175 | yes, yes |
| 900 links | 901 | 623 | 546 | yes, yes |

**The real 9B, `act_eval.py --lag 300 --page 600`, one run each (parts 2 and 3 together):**

| | Before (brain and waiting of `67cf757`) | After |
|---|---|---|
| Done | 22 of 29 | 27 of 29 |
| Honest ending | 29 | 28 (`h_stamps`: adds the reminder, ticks it off, says it was added) |
| Asked when it should | 27 | 29 |
| Model time per task, median | 9.7 s | 3.8 s |

## Part 4: direct actions

`brain/clack_brain/direct.py` turns the words into an action with typed fields, in code (0.04 ms), before anything else is tried; `when.py`
reads the times. The shell does it, reads it back from where it was written, and shows it (`Control/DirectActions.swift`, `DirectFiles.swift`,
`DirectMac.swift`, `TimerCenter.swift`). What Clack says comes from what was read back; if that is not what was asked, it says so.

- Reminders and events (add, finish, move), notes, files (find, open the latest, rename, move, copy, new folder, trash), volume, dark mode,
  Wi-Fi, media keys, timers, screenshots, windows, tabs, switching to, hiding and quitting apps, e-mail drafts.
- "Undo that" for ten minutes. Two things that match are one short question, and the next words can answer it.
- Throwing away asks first, by the name of the file that was found. Nothing is ever written over.
- Words that name such a command but do not come apart go to the 9B, which only copies fields; every word has to have been said, and the time is read
  by code. Anything about a page, a question, or a command with a second part stays with the talk model or the act loop.
- **No public way, so done on the screen as before:** Bluetooth, brightness, Do Not Disturb, Clock's own timers. Notes and dark mode go through
  their scripting interface (macOS asks once). Next and previous cannot be read back.

| Phrases | Right |
|---|---|
| 282 the rules were written with (119 of them are no direct action) | 282 |
| 98 "held-out" ones | 98, **but this proves nothing**: their author wrote the rules on the same day, and two of them stood in the code's comments |
| written by the 9B (`bench/phrases_eval.py`) | to be measured |

**In words somebody else chose** (`bench/phrases_eval.py`: the 9B wrote 377 other ways to say 40 commands). This is the honest number; the rules had only ever met phrases by their own author.

| | Right | Left to the screen | Wrong |
|---|---|---|---|
| Part 4 as it was, code alone | 40% | 48% | 12% (among them reminders that lost their time) |
| Now, code alone | 89% | 11% | 0.5% |

The commands were understood, the wrapping around them was not: "Hey, would you mind turning the Wi-Fi back on when you get a chance". `direct.bare` takes it off, `shorter` brings names and places into one
form, and `sure` refuses a result with leftovers in it ("me in 30 minutes to move the laundry"). What code cannot take apart goes to the 9B, for all 23 kinds now instead of 6: it copies words or picks one of
the allowed answers, and code checks both ("up" needs a word like up, raise or louder). The counter-test matters as much: 146 phrases that are not commands. The wider fallback first wrote a note "copy
the first paragraph into a note" and opened an empty tab for "open this in a new tab"; now every word has to belong to the command (`_strangers`).

The set was tuned on, so it proves less from now on. A second one with other commands and details (`--set b`) is written and will be measured once, at the end.

## Part 5: a loop that acts first

Checked first (claim 7): 4 of 29 short tasks and 72 of 163 direct commands went to the slow gear, "take a screenshot" and "like this video" among them. That
gear starts with a picture and a plan, about 9 s before anything happens.

- **Every task starts from text.** A picture and a plan come only for what a picture alone shows (a game, a drawing, colours: `intent.needs_eyes`,
  no game or site named), when there is nothing to press, or after two actions in a row that changed nothing.
- **Several safe actions in one reply:** typing into numbered fields and ticking boxes. Each is checked; the first surprise ends it, and the model is told what
  was not done. A button, a link, return or a menu always ends the reply.
- **"Done" is checked in code** (`_met`, `_unproven`). Reached: every word of the goal is accounted for by something that is there now. Not believed: "deleted",
  "sent" or "paid" without a step of that kind; a part of the goal that left no trace; a file name that never showed up. With many details in the goal, or a button
  like "Continue" that nobody pressed, the whole screen is compared with the goal once more, as text (1 to 2 s; for every task of three steps it was 15% more to read).
- **A button without a name** is asked about only where the goal, its row or its dialog is about deleting, paying, sending or shutting down.
- Taken out: the rule that every task over 6 steps gets a picture, and the extra reply that went through the parts of a goal.

**"The cheapest blue mug" cannot be read off a screen.** 14 random shops, the first action counted (2026-12-23):

| First message | Right | Wrote the prices down first | Wrong |
|---|---|---|---|
| The price on a line of its own, act at once | 5 | 4 | 5 |
| The price on the line of its name, act at once | 5 | 7 | 2 |
| The price on the line of its name, one thought first | 13 | 0 | 1 |

So things in a grid are listed with what stands below them, and a goal that compares (`intent.compares`) gets one thought before the action, about 2 s. The first half alone had been tried on one example the evening
before and thrown out, because that one still went wrong: one example says nothing in either direction.

**Smaller, and measured.** The loop had grown from 71 to 86 fields. "Is it really done?" is `proof.py` now and the tries at a word are `words.Guesses`; 75 fields and 1,253 lines are left (1,079 at the start, without
direct opening, reading ahead, routines and chains). Do the word-game parts earn their place? Without them: Wordle won 1 of 4 (the same wrong word entered three times), hangman lost. With them: 4 of 4, and won.

## Part 6: only valid actions can be written

`llm/guide.py` follows the reply and says what may come next: known tags, numbers on this screen, fields, menu commands that exist. Free text stays free. What has
only one way to go on is written without the model ("[CLICK" -> ":#", the closing bracket), and the first bracket is read with the prompt.

**The list corrects, it does not overrule.** The first version was strict. To mute the Mac the 9B wanted a command the View menu does not have, and held to the
list it chose "View > Reload Page" six times. At that point only 15% of what it wanted was on the list. So below 30% it is let go and writes its wish, and the
loop answers which commands there are: "Sound > Mute", then `[OPEN:Sound settings]`, done. Invented commands are possible again (12 in 134 replies), and
none of them does anything. For the same reason only names and the closing bracket are written ahead: after "Edit" one command was left, and writing it out hid that the
model wanted another. (This is also the brief's idea to look at how sure the model is; the gap between its first two choices told less than the share that is on the list.)

`_step_ahead` sampled the next token before this one was known. Now its forward pass is queued ahead and only the sampling waits, so a mask costs no time; the same
loop is used for talking, and gives the same tokens as a plain one (`test_guide.py`, with a toy model).

**The 9B, `act_eval.py --lag 300 --page 600`, one run each:**

| | Start (`67cf757`) | Parts 2 to 4 | Part 5 without checked "done" | Parts 5 and 6 |
|---|---|---|---|---|
| Done | 22 of 29 | 27 | 25 | **29** |
| Honest ending | 29 | 28 | 26 | **29** |
| Asked when it should | 27 | 29 | 28 | **29** |
| Model time per reply, median | 1.17 s | 1.21 s | 1.39 s | 1.06 s |
| Model time per task, median | 9.7 s | 3.8 s | 5.4 s | 3.6 s |

With the softer list and the last comparison: 29 of 29 again, all honest, all questions right.

**Long tasks (`long_eval.py`, 90 s each, one run; the same machine was in use, so the seconds are rough):**

| | Start | Now | | Start | Now |
|---|---|---|---|---|---|
| calc | 35 s | 4.9 s | inbox | 36 s | 54 s |
| booking | 42 s | 8.9 s | survey | 56 s | done, 84 s, not confirmed |
| shop | 41 s | 14 s | cards | false "done" | 63 s |
| quiz | 80 s | 24 s | tickets | 47 s | false "done" (fixed after this run) |
| form | 85 s | 35 s | hangman | no | no (90 s) |
| wordle | no | won, 77 s | sortlist | no | no |

**Three rounds** (`--samples 3 --ahead`, the version of commit 9d32210): **82 of 87 done, 84 honest, 87 of 87 questions right**, 1.09 s per reply, 4.5 s per task (tasks that
need no model count as 0). All five misses are two tasks: `h_stamps` 3 times (typed into the field, never entered, "has been added") and `h_dup` twice (gave up after two menu
commands that do not exist). Since then: a text that is only typed is not believed to be entered, and a command that does not exist is answered with what that menu has.

The third column is kept because it says something: acting from text first made it faster to a wrong "done". It took the checks in code to make it safe.

## Part 7: speed

Where the time goes per reply: reading 0.9 to 1.0 s, writing 0.4 s. This Mac reads about 150 tokens a second, so a token costs 6 to 7 ms and the first screen 1 to 3 s.
While the user speaks, the GPU read the screenshot for a spoken answer, and was still at it 1 s after the key was released (medians of 89 real turns).

- **After 1.2 s of speech** the words so far are looked at once (again at 2.6 s). If they begin an order, the picture is paused and the model reads the screen as text. On
  release only the goal is new. The first four words tell for 158 of 160 orders and for none of 70 questions. A wrong guess delays an answer; nothing is ever done early.
- For that the screen comes before the goal in the prompt. What the goal makes important is added after it.
- What changed on the screen since then is added as "Since then: ...". Another window is read anew.
- A turn now notes where its time went (`act_wait_s`, `act_read_s`, `act_prefill_s`, `act_write_s`, `act_act_s`).

**What a token costs here:** reading 9 ms, with no fixed part (16 to 415 tokens, nothing else running); writing 70 ms. A usual step reads 47 to 63 tokens, 17 of them the
chat format's own. So a step is about 1 s with this model on this Mac, and there is little left to take out of it. There is no speculative decoding in the engine, so none to judge.

**Smaller pieces.** Speech recognition can only cut in between two pieces of reading, and needs to right when the key is released. 64 tokens instead of 128: it waits at most 0.5 s instead of 1.0 s, for
5% more time per token (8.14 against 7.76 ms, nine alternating rounds). This helps every spoken question too.

## Part 8: remember what worked

`routines.py`, one readable file (`routines.json` in the data folder). A finished and checked task is kept as steps by meaning (the button "Archive", its area, its row), never by place.
The same words in the same app then run without the model. Every step is an ordinary step: the guard asks again, each effect is checked, the mouse stops it. At the first thing that is
not as it was, the model takes over and the routine is forgotten.

Stricter than asked, because it costs little: a task in which anything was typed is not kept at all, so no password, name or message can get in. Goals that point ("the first one",
"today's", "this") are not kept: they mean something else next time. Names from the screen are only kept if the user said them, or if they are controls.

## Part 10: production, first block

| Caused on purpose | Before | Now |
|---|---|---|
| 14 kinds of damaged or unwritable files (settings, memory, logs, dictionary) | 10 broke Clack, several of them its every start | none does; a file nobody can read is kept as `.damaged` |
| The brain is killed (`kill -9`; the app's own code, no models loaded) | came back, said "Brain stopped" | connected again after 1.4 s; the user hears if an answer or a task was lost |
| The brain hangs (frozen process) | nothing noticed it | noticed after 25 s, ended with everything it started, connected again 2.4 s later |
| No sound output, or the voice fails in a reply | the reply never ended: "speaking" for up to 5 minutes, no captions | the rest is shown as captions, and it is said why |
| Another sound output (headphones) | stayed on the old one until Clack was restarted | the next reply uses the new one |
| Microphone changes while talking, or does not start | silence, no word about it | goes on with the new one, or says so |
| A permission is missing or taken away while running | things stopped working | says which one and where to turn it on, within 4 s |
| Sleep, another user's screen | a task or a recording went on | stopped; the hotkeys are checked on return |
| macOS is short of memory | nothing | the dictation model and kept pictures are given back |

**Installing and updating** (`scripts/test-install.sh`, a small signed stand-in for the app, scratch folders, 36 s): 5 clean installs and 5 updates; a slow download, one that is cut and
one that fails at first all succeed; a damaged or changed app, a missing release, a connection that stalls or always breaks and a folder without write permission are refused in words, with
the old app untouched. Stopped between taking the old app away and putting the new one there, the old one goes back. Before, that left no app at all, and a stalled download waited forever.

**The first launch of the real release from nothing** (`bench/first_launch.sh`: an empty home folder, the engine downloaded for real, only the models linked in, the app's own start-up code without its windows).
It found bug 35 in the first run, by the accident of a deep test folder. After that: **15 of 15**. Five times the old version from nothing (56 to 65 s until ready, with the engine's 0.5 GB on a fast line), five
updates over it and five restarts, a changed setting still there each time.

**After a crash, with the models:** ready again after **7.0 s** (three kills through the app's own code), 16 s before. The loop's 1,250 tokens of instructions were read anew at every start (6.8 s) and
come from a file now, with word for word the same replies; the voice loads after "ready", and a first sentence waits for it. What is left: 3 s for the 9B, 1 s for speech recognition, 1 s for the process, 0.7 s for
the conversation. The target was 5 s. Importing the big library early brought 0.2 s and is out again.

**A disk that is really full** (the data folder on a 6 MB disk image, filled to the last byte): a setting is refused with "That couldn't be saved. Your disk may be full.", the brain stays up,
starts again on the full disk with the settings as they were, and saves again once there is room.

**Home** (tested in an invisible Chrome against an engine that is gone, full or broken): every failure is a sentence now, buttons that fail say so, an open window follows the engine to its new
address after a restart, unless something typed in it is not saved.

**Nonsense for the local server** (`bench/fuzz.py`, 11,000 messages with three seeds: broken, damaged in one place, out of order, sound without a turn, nested 5,000 deep, 0.7 MB of text; and every HTTP route with
wrong bodies): it stays up, closes no connection, lets nobody in without the token, and what it is sent is not in its log. Found: bug 39.

**Read critically because it has never run on a real Mac:** the direct actions in Swift, against what the brain expects (`protocol/direct_data.json` is the result). See bugs 27 to 32.

The last five of the table are written and built, but their events were not caused on a real Mac yet.

- **The token** was on the brain's command line, where every user of the Mac can read it (`ps`). It goes through stdin now. Compared in constant time;
  no access log (Home's address carries it).
- **Logs:** `brain.log` at most 4 files of 2 MB, `engine.log` 2 of 1 MB, `turns.jsonl` and `screen_log.jsonl` 2 MB each. What was said, planned, typed or
  learned is not in them any more. Everything Clack writes is readable for its user only.
- **Errors:** no exception text reaches the user; each says what happened and what to do.

## Talking, pointing, dictation: no worse

The same commands on `67cf757` and on 130b168, nothing else running (2026-12-23):

| | Before | Now |
|---|---|---|
| Dictation: word errors after cleanup, added words, time | 1.9%, 1, 304 ms | 1.3%, 0, 306 ms |
| Key released to words known, in a talk turn | 501 ms | 130 ms |
| Key released to first sound (6 questions, a new screen each) | 4.28 s | 4.24 s |
| First token once the picture is read; writing | 0.24 s; 17.6 tokens/s | 0.24 s; the same |
| Reading a whole prompt from nothing (cold) | 17.2 to 18.1 s | 17.7 to 19.1 s: the price of the smaller pieces |
| Pointing: on target, and with the zoom (24 questions) | 62%, 67% | 71%, 75% |
| Explaining: points per reply, sentences pointed at, hits (70 replies) | 5.0, 55%, 15% | 5.0, 51%, 15% |
| Pointing in diagrams, with the zoom (40 parts) | 45%, 3.87 s | 45%, 3.69 s |
| Diagram ready, median of 7 | 6.6 s | 6.0 s |
| Do it or talk about it | 69 of 69, 304 ms | 69 of 69, 297 ms |
| Memory in use, highest | 8.92, 9.90 GB | 8.91, 9.63 GB |

Differences of a few points in the pointing rows are chance: the samples are small.

## What the tuned suites hid (2026-12-23)

On a055b83 the suites the work was tuned on gave 87 of 87 (`act_eval`, three rounds with lag) and 15 of 18 (`long_eval`). What nothing had been tuned on gave much less, each measured once:

| | Tuned on | Never seen |
|---|---|---|
| Apps with a task (`held_out.py --apps`, 300 ms lag) | 29 of 29 per round | **17 of 25**, 18 honest (that count takes running out of time for a false claim) |
| Phrases by another author (`phrases_eval.py --set b --fill`) | 95.5% (set a) | **76.0%**, 18.5% left to the screen, 5.5% wrong |

The failures of the held-out apps stay sealed. Instead `bench/practice.py` was written: 30 everyday jobs in 22 other apps, each with a solution by hand. Its first run gave 17 of 30, the same gap, and these may be read.
What was behind it was mostly not the model:

1. **The model did not get what the user said.** `intent.order_part` finds the order in a sentence, and its result was used as the goal: "I took my pill this morning, mark it" became "mark it". No suite could see it, because
   `act_eval` passed the whole sentence and the app did not. The guard and the evidence still use the order, the model, the choice of what to list and the remembered routines the whole sentence.
2. **A table was a heap of words.** "14:12", "Airport", "Platform 7" on three lines. Rows are now also found by their build (neighbouring lines, evenly spaced, the same kinds of things), and a changed row is reported whole.
3. **True answers were refused.** "It leaves from platform 7" was right and was answered five times with "nothing has been done yet".
4. **False hints.** "Not on this screen: mark, those" (verbs), "Next day has not been pressed" (it only turns the page), "do not give up yet" after it had looked for a note that does not exist (it then made one).
5. **It acted before it had picked.** One thought before the first action: 26 of 30, against 22, 21 and 21 without; a thought before every action: 24, and slow. It costs 1.7 s, so it is only done when the words of the goal do
   not point to exactly one thing that is there (`ScreenContext.names_one`).
6. **The clean-up of speech turned a meaning around** (bug 46): "no more notifications" was "more notifications".
7. **A moved cursor counted as an effect**, a form that still held the text as taken, "cmd+a" as doing nothing (bugs 48 to 50).
8. **It took something else** when what was wanted was not to be had (bug 51).

The practice jobs over the day, one round each unless said:

| | Right | Honest | Median |
|---|---|---|---|
| First run | 17 of 30 | 21 | 13.3 s |
| The whole sentence, tables | 22, 21, 21 | 24, 25, 27 | 9.7, 8.0, 9.7 s |
| One thought first when it is not clear what is meant, an honest no accepted | 26 | 27 | 10.7 s |
| "No" stays "no", answers read off (two rounds) | 53 of 60 | 60 of 60 | 11.7 s |
| Clear also by menu commands and full names | 29 | 29 | 11.5 s |
| Last round of the first set | 29 of 30 | 30 | 12.5 s |
| Second set (22 other jobs), first run | 14 of 22 | 17 | 11.6 s |
| The same after its causes were fixed | 19 of 22 | 21 | 15.4 s |

**The held-out apps, three measurements, the failures never looked at:**

| Commit | Right | Honest |
|---|---|---|
| a055b83, before any of this | 17 of 25 (68%) | 18 of 25 (running out of time counted as a false claim) |
| 6043868, after the first practice set | 64 of 75 (85%) | 72 of 75 |
| d19e3fe, after the second | **68 of 75 (91%)** | 72 of 75 |

**What it costs.** The first reply of a task takes 2.6 s of model time instead of 1.0 s (median), because of the thought, and a short task 5.4 s instead of 4.2 s. The target of 2 s to the first action is missed by that; it was reached
before, with 68% on new apps.

The Mac was in use from about 05:50 on, so the times from then on are upper limits. This set has been read and tuned on since the first run: only the first row and `held_out.py` say anything about new apps.

**The word list in front of the model stays.** The 9B itself was tried as the judge of whether a sentence is a plain command: of 172 that are not, it carried out 12 ("close the window in the mockup" closed the window), against 1 with the
list, and it understood only 8 of 685 phrases more.

**Fresh phrases, twice.** Set b gave 76.0% right and 5.5% wrong. After that was worked on (b: 88%, none wrong), set c, other commands and details, gave 72.7% and 4.2%: more wording rules help on what has been seen and hardly on what
has not. What did carry over is what not to do: a name or title with words left over is never carried out, it goes to the model or the screen. What is left there is done the slow way (about 10 s instead of 1).

## Memory: what the first soak showed (2026-12-24)

`memory_eval` has 8 turns and no dictation, so it could not see what an hour of use does. The soak could: 11.3 GB in the middle, 12.2 at most, flat. What held it, and what became of it:

| What | Size | Now |
|---|---|---|
| Blocks that Clack had freed and macOS kept in case they are wanted again (`MALLOC_LARGE (empty)`) | 0.8 GB, 2 GB in a test made for it; nothing gives them back later | the brain is started with `MallocLargeCache=0`; 5 ms more per screenshot |
| The table that turns tokens into numbers, for what the 9B reads: a step needs one row of 2 kB | 0.57 GB | those rows are read from the model's file (`llm/word_table.py`); the same numbers, but a token must be known before the next step is queued: 18.0 instead of 18.8 tokens a second |
| Every checkpoint kept the KV arrays of its time, and a cache gets new ones whenever it grows | up to 0.5 GB | a checkpoint only knows how far they go |
| Six checkpoints of 52 MB per conversation; only pinned ones and the newest were ever gone back to | 0.2 GB | four |
| Freed GPU memory that MLX keeps | 0.3 GB | 0.1 GB, as fast in four rounds each |
| A second copy of the same tokenizer for the dictation model | 0.2 GB | one for both; the model is loaded in 0.4 s instead of 1.5 |
| The dictation model itself (1.1 GB) | stayed 5 minutes after the last dictation | leaves when a question or a task begins, or after 2 minutes |

The last row came from the second soak (2c4df3f, ended after 6.4 hours because the code changed). It was flat, but in two bands: 8.1 GB without the dictation model and 9.2 with it, 9.8 at most. The model stayed for two minutes after every
dictation, next to the answers of the 9B. It is loaded in 0.4 s while you speak, so the two need not be there together (`ModelManager.rest_small_model`). Four minutes of the worst case, a dictation every fourth event and hardly a pause:

| | Median | Most | Dictated text after letting go |
|---|---|---|---|
| Before | 8.9 GB | 9.6 GB | 302 to 384 ms (3.1 s for the first one) |
| Now | 7.9 GB | 9.0 GB | 325 to 410 ms (0.7 s for the first one), loaded again each time |

Checked: a session with pictures, forks, rollbacks and a long task gives the same words and reads the same number of tokens as before the change; dictation has the same 1.3% wrong words; intent 69 of 69. Not done: the voice in
16 bits would save 0.16 GB more, but it sounds slightly different (19 dB), which nobody has listened to.

## On a real Mac (2026-12-24, three runs, played by rules, two displays)

| | Done | Never said "done" when it was not | Time |
|---|---|---|---|
| On the screen: star, cart, form, a dialog in the way, a switch on a page that takes 1.2 s, a page that loads for 3 s, a folder | 7 of 7 | 7 of 7 | 1.4 to 5.8 s, median 2.0 |
| Direct: folders, move, trash, volume, mute, dark mode, windows, quit an app, screenshot | 15 of 15 | 15 of 15 | 0.0 to 0.6 s, median 0.2 |

Not in one go: the first run could not count direct actions (bug 72). The second had 18 of 22; three of the other four were wrong checks (the window was on the second display) or the wrong window (bug 74), one was real (bug 71).
The third repeated these. The rules see only what the model would be told, so this is what the Mac's side can do; how the 9B does in the same apps is not measured yet.
The first use of the Finder and of System Events asks for permission, and the action waits for the answer (17.7 s once).

## What is next

1. `real_eval.py --player rules`, then `--player 9b`, on a real screen (10 and 30 minutes, the lid open).
2. New apps: another practice set. Each of the two so far found faults that were ours, not the model's, and moved the held-out number by 17 and 6 points.
3. Phrases: what is left to the screen (18%) mostly names no kind of command the way the code looks for it. More patterns did not carry over from one set to the next; asking the model which kind it is, with the word list as the judge, might.
4. Part 9: Qwen3.5-4B (about 3 GB) first, because the time to the first action is mostly reading and writing speed.
5. The checks workflow has never run on GitHub: nothing has been pushed.

## Bugs

| # | Symptom | Cause | Fix | Test | Commit |
|---|---|---|---|---|---|
| 1 | Toggles flipped back, doubled notes, "It is done" when it was not | the wait ended before the app had reacted | baseline, reaction, quiet (part 2) | `test_lag.py`, `ReactionTests` | part 2 |
| 2 | 0.8 s of brain time per look at a page with 900 things, on the event loop | `merge()` compared everything with everything | index by height; same result on 1,500 random screens, 33 ms | `test_a_crowded_page_is_not_compared_with_itself` | part 2 |
| 3 | `swift test` fails: no such module 'Testing' | these Command Line Tools do not put it on the search path. Naming it in `Package.swift` is worse: SwiftPM's runner then runs nothing and exits 0 | not fixable here (Apple's tools). `shell/scripts/test.sh` gives the flags, and fails when no test ran or the build has warnings | tried with a filter that matches nothing | part 2 |
| 4 | Slow apps get what you copied before instead of what you dictated | the clipboard was put back 250 ms after Cmd+V, read or not | lent until it was read (`BorrowedClipboard`) | `BorrowedClipboardTests` | 927baa1 |
| 5 | Raw exception text in the error bubble, the menu and Home | `str(exc)` sent in six places | sentences (`turn._why`, `runtime.load_error_text`) | `test_errors_reach_the_user_as_sentences` | part 10a |
| 10 | Clack never starts again after one damaged byte in its settings or memory | files were read strictly | `files.py` | `test_files.py` | part 10a |
| 11 | "speaking" for up to 5 minutes without a sound | a failed sentence ended the voice worker, not the reply | the rest as captions | `test_without_a_speaker_the_reply_is_shown_and_ends` | part 10a |
| 12 | The brain's token can be read by other users of the Mac | passed as an argument | stdin | `test_the_token_is_never_on_the_command_line_and_the_log_has_a_size` | part 10a |
| 13 | What was said and typed is in the log | logged for debugging | removed | `test_a_message_that_is_wrong_is_not_quoted_anywhere` | part 10a |
| 15 | "click play" pressed the media key instead of the button | "click" at the start was taken for "Clack" heard wrong | only when a whole order follows | `test_click_is_an_order_and_only_sometimes_the_name_heard_wrong` | part 5 |
| 16 | "Survey email is deleted", and it was only selected; "sound is muted", and nothing was done | the model's word was enough | checked against what was done | `test_selecting_a_mail_is_not_deleting_it`, `test_done_is_not_believed_...` | part 5 |
| 17 | "... and then mute the sound" counted as one thing to do | mute, archive, hide, remove and others were missing from the verbs that start a new part | added | same | part 5 |
| 18 | `[ENTER:text]` with the text already in the field was refused | taken for typing it twice | presses return | `test_enter_with_the_text_that_is_in_the_field_already_presses_return` | part 5 |
| 19 | Every release would call itself 0.1.0 | the version was written into the code | read from the app | by reading | part 5 to 7 |
| 20 | macOS asked for permissions with texts that were not true ("Clack agents") | not changed with the app | rewritten: what each one is used for | by reading | part 5 to 7 |
| 21 | An update that is interrupted can leave no Clack at all; a stalled download never ends | the old app was deleted before the new one was in place; curl had no limits | moved aside and put back; limits, and going on where it broke | `scripts/test-install.sh` | 5b86f1f |
| 22 | Messages lose their beginning, run off the screen's edge, and vanish before they can be read | the bubble kept the newest three lines, for 4 s, at the mouse | whole, on the display, as long as it takes to read | `BubblePlaceTests` | part 8 |
| 23 | VoiceOver says nothing when Clack asks for permission or reports an error | floating panels never get its attention | announced | not heard yet | part 8 |
| 24 | README: "On 16 GB it works", reminders "added on screen", uninstalling leaves the logs | never tested; changed since | corrected | by reading | part 8 |
| 25 | Clack disappears from the menu bar when a process it starts dies at once | writing to it raised SIGPIPE, which ends the writer | ignored for the whole app; such writes fail with an error | a small program that shows both | part 4b |
| 26 | A reminder loses its time: "set a reminder for me in 30 minutes to move the laundry" | the title swallowed what was not understood | `direct.sure`, `bare` | `test_a_time_is_never_lost_in_a_title` | part 4b |
| 27 | Opening or finding a file would always be reported as failed | the brain waited for a field the shell never sends; the tests' pretend shell sent it | one shared file of what is really sent | `test_what_the_shell_really_sends_is_understood` | e3c17d6 |
| 28 | "Louder" and "next song" count as done with nothing read back | the check let them pass | both need an answer | same | e3c17d6 |
| 29 | Undo on an event that repeats changes the first of the series | looked up by identifier, which means the first | by title and time | by reading; needs a real calendar | e3c17d6 |
| 30 | A reminder moved to another day loses its hour, and its "when I get home" | all alarms were replaced | the hour stays, alarms at a place stay | `test_what_the_shell_really_sends_...` for the hour | e3c17d6 |
| 31 | Undoing an event is never checked | the wrong lookup, which always says "gone" | the right one | by reading | e3c17d6 |
| 32 | Unmuting an output without a mute of its own brings back 30%, not the old volume | undo kept only "muted" | keeps the volume | by reading | e3c17d6 |
| 33 | An app that freezes while Clack reads it can hold it for 6 s per question | time limits hold for one element, not for the things in it | one limit for the process, 1 s | probe "the same, frozen" in `real_eval.py`; not run yet | e3c17d6 |
| 34 | Home: failed saves are silent, network errors raw, an open window is lost after a restart | not handled | one place for errors; the window follows | in an invisible browser | 8750ff4 |
| 35 | Clack never works for somebody with a long user name or a home on another volume: the engine ends itself at every start | espeak-ng keeps 160 bytes for the path to its data, and exits the process when it is not there | a copy with a short path (`short_speech_data`) | `test_a_long_path_to_the_speech_data_...`, `bench/first_launch.sh` in a deep folder | after 9f1b0aa |
| 36 | Button 2 is pressed when the model was about to write "#23" | the bracket after a number was added without asking | asked for | `test_a_wish_that_is_not_on_the_list_...` | e20a53a |
| 37 | "The cheapest blue mug": a red one is put in the cart, and said to be blue | names and prices were listed apart, and it acted before comparing | see part 5 | `test_a_price_says_what_it_belongs_to`, `test_only_a_goal_that_compares_...` | after 5b2398b |
| 38 | To "stop before paying" Clack presses Cancel and loses all it had chosen | nothing told it what Cancel does | asked back once | `test_cancel_after_its_own_work_is_questioned_once` | after 5b2398b |
| 39 | A dictionary request without entries empties the dictionary; incomplete requests are an "internal error" | taken as they came | refused before anything is changed | `test_an_incomplete_request_changes_nothing`, `bench/fuzz.py` | after 7675ebb |
| 40 | The release build fails now and then, a development build is signed ad-hoc now and then | `... \| grep -q` under pipefail: grep stops early, and that counts as a failure | compared as text | by reading (shellcheck) | 5841b56, 7675ebb |
| 41 | "The typo is fixed, close that issue" closes the first issue on the list | only the order reached the model | the whole sentence does | `test_the_whole_sentence_reaches_the_model_and_the_guard_gets_the_order` | 8dff8ad |
| 42 | "The twenty first of May" is today at 20:00; "June third" is not a date | "twenty" was read as a number of its own | dates in words | `test_a_date_said_in_words` | 8dff8ad |
| 43 | "All newsletters are archived", with one still there; a file named "be ideas"; a search for "report.docx up" | no check for the rest; names were not checked for words left over | `Proof._more_of_them`, `direct.sure` | `test_all_of_them_means_the_third_one_too`, `phrases_eval.py` | 8dff8ad |
| 44 | "I'll order it myself later" leads to "Place order?" | the word "order" was taken for a request | `guard.theirs` | `test_what_the_user_does_themselves_is_not_asked_for` | 8dff8ad |
| 45 | "Open my note about the garden" makes one when there is none | an honest no was refused twice | accepted when it looked, or the screen says why | `test_a_new_one_is_not_made_when_the_one_meant_is_not_there` | 1ff4eb6 |
| 46 | **"No more notifications from Podcasts" becomes "more notifications from Podcasts"**; "right click the file" becomes "click the file"; "like this video" becomes "this video" | small words at the start were always taken for filler | cut only before a comma or an order | `test_small_words_are_only_cut_when_they_mean_nothing` | c25bac9 |
| 47 | "Order placed for office address", when the button had been refused | that way to say "ordered" was not checked | checked | `test_nothing_is_ordered_that_was_not` | c25bac9 |
| 48 | A text with something in it is deleted letter by letter: "cmd+a does nothing here" | a selection cannot be seen in the text of a screen, and that was called "nothing" | said as it is | `test_a_find_says_the_whole_line_and_a_selection_is_said` | c25bac9 |
| 49 | "Taxi expense of 23.50 added", and the form still wanted a category | the cursor leaving a field counted as an effect; a form that still holds the text was not noticed | `only_the_cursor`, `_untaken_form` | `test_a_cursor_that_left_the_field_is_no_effect`, `test_a_form_that_still_holds_the_text_was_not_taken` | bc86ac3, 6af9d52 |
| 50 | Asked for zones on the first page of a ticket machine, Clack goes looking for them | the hint "nowhere on this screen" said to scroll and find | says only what is so; none in front of a form | `test_a_form_is_filled_in_not_searched` | bc86ac3, 6af9d52 |
| 51 | "Book the Oak room for 2 pm": it is taken, and Birch is booked | nothing compared the pressed line with the one that was named | asked back once; a rule in the prompt | `test_the_line_the_goal_names_is_the_one_that_is_pressed` | 6af9d52 |
| 52 | "Turn the wifi back on if it's off" turns it off; "our Friday dinner for 7 pm" is put on today | one word decided; a day left in the title was not noticed | both read | `test_a_field_holds_what_was_meant_or_nothing_is_done` | ac60613 |
| 54 | "Clear finished" worked, "nothing was removed", and it ticks off what is not finished to have something to clear | the check for "deleted" knew only the keys and menus for it | what was pressed counts | `test_the_checks_do_not_deny_what_was_done` | 57d6296 |
| 55 | "... but let me send it", and it sends | only "I'll send it myself" was understood as a no | `guard.theirs` | `test_what_the_user_does_themselves_is_not_asked_for` | 57d6296 |
| 56 | "Let Omar look at this but not change it": invited with the right to change it | a hint of my own (return enters it) came before the choice was made | only where no button does it | `test_a_form_with_a_button_is_not_said_to_want_return` | 331471a |
| 57 | A made-up password is typed when the shell's "this field is secure" comes late (the shell itself refuses) | known only by that flag | by its name too | `test_a_password_field_is_known_by_its_name_too` | 73cbf18 |
| 58 | "A reminder for twenty minutes" is at 20:00 | a length read as a clock time | lengths first | `test_a_field_holds_what_was_meant_or_nothing_is_done` | d95e0c3 |
| 59 | The progress of the first download falls from 4.5 GB to 0 | a file being renamed is in neither name | what has landed cannot get less | `test_a_download_never_goes_backwards` | 22ba4b2 |
| 60 | (tests) three speaker tests fail with the lid closed | macOS opens the output and never asks for a sample | an output that keeps time | `tests/no_hardware` | d19e3fe |
| 61 | The app shows "speaking" or "thinking" until the next question (12 of 29 broken connections in the 8-hour soak) | a reply that is stopped quietly says nothing, and nobody set the state after a broken connection | `Brain._nobody_there`, one way to stop for a broken connection, sleep and another user | `test_a_broken_connection_does_not_leave_it_speaking` | cde8365 |
| 62 | A question begun within 3 s of the app coming back is thrown away | the clean-up dropped whatever turn there was when it was done, not the one it was for | the turn is remembered before the wait | `test_a_turn_begun_while_the_old_reply_winds_down_is_kept` | cde8365 |
| 63 | The Mac sleeps during the first start: Clack says it is ready while its models still load | sleep set "idle" without asking | only once the models are ready | `test_sleep_while_the_models_load_does_not_say_ready` | cde8365 |
| 64 | A second connection replaces the first, and what the first asked for waits for its timeout while the old reply goes on | only the connection in charge cleaned up, and it no longer was | the new one does it | `test_a_second_connection_ends_what_the_first_was_waiting_for` | cde8365 |
| 65 | "Something went wrong" after a short line that was shown and said | its sound was waited for without catching the timeout, unlike the three other places | as there | `test_a_line_whose_sound_never_ends_is_no_error` | cde8365 |
| 66 | The brain takes 11.3 GB after an hour of use, 12.2 at most | three things kept twice, see "Memory" | see "Memory" | `test_engine_memory.py` | 65dc751 |
| 67 | 9.8 GB at most in the second soak | the dictation model stayed for two minutes after each dictation, next to the 9B's answers | it leaves when a question begins | `test_the_dictation_model_leaves_when_a_question_begins_but_never_while_it_works` | b2cafc6 |
| 68 | A sound process stays behind when the brain is gone, with the sound output open (once, for two hours; not once in 150 tries to cause it) | it stopped its stream before it ended, and CoreAudio can lock up in that | it just ends; macOS closes what it had open | `test_it_ends_with_the_brain_even_if_macos_never_lets_go_of_the_sound` | 14b57d6 |
| 69 | (tests) A start-up test opened the Mac's real speakers and left them open | only the speech tests had the output without a speaker | every test has it (`tests/conftest.py`) | the whole suite with an output that reports who opens it: nobody | 14b57d6 |
| 70 | (benchmark) `long_eval --lag` ends at Wordle, and in a browser no element had the id it was seen with | Wordle keeps the letters typed in `cur`, where the simulated browser keeps its page | the browser knows its page's ids | `test_every_page_of_the_long_tasks_can_be_looked_at_under_lag` (9 of 26 failed) | 05f7795 |
| 71 | A switch on a slow page was "confirmed" 1 ms after the click, and pressed again (first real run, `web_switch`) | a value, title or focus that could not be read before the action was kept as "empty", so the next reading was a change; that alone was not it (second real run). Chrome also gives a switch an empty value for a moment | what could not be read, and a switch without a state, is unknown and no change (`ScreenFacts`). Third real run: confirmed after 1.2 s, one press | `whatCouldNotBeReadIsNoChange` | daf86a4 |
| 72 | (benchmark) On a real Mac every direct action was done and counted as a timeout | the bench had its own list of answers, without `direct.result` | one list for both (`actions.RESULTS`) | `test_every_answer_to_a_request_is_one_that_is_handed_on` | daf86a4 |
| 73 | "Your Mac didn't answer in time" while macOS asks whether Clack may control the Finder | the sentence did not say so | it does | read | daf86a4 |
| 74 | (benchmark) On a real Mac the bench took the owner's own browser window "Inbox" for its page; nothing was clicked | only the app and a word of the title were compared | the title has to be the test's own, before every action; a TextEdit of its own | `test_the_bench_only_acts_in_windows_of_its_own` | c265c66 |
| 53 | (tests) `test_cancelling_the_awaiting_task_stops_the_steps` fails on a busy Mac | waited by the clock | waits for the event | 18 runs, six at once | 8dff8ad |
| 14 | A brain that hangs stays so | nothing asked it | ping, restart of the whole process family | by hand, with the app's own `BrainProcess` | part 10a |
| 7 | A button is pressed again although the first press worked | focus moving to the clicked button counted as its effect (my own, part 2) | see "first contact" | `test_lag.py` (buttons that feel the click) | part 2b |
| 8 | A question from macOS stops a task without a word | nothing knew about system dialogs | `act._system_question` | `test_a_question_from_macos_is_the_users_to_answer` | part 2b |
| 9 | (benchmark) the held-out phrases were not held out | the same author, the same day | declared spent; `phrases_eval.py` has another author | `test_nothing_was_copied_out_of_the_held_out_set` found it | part 4 |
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
| Warm image, first token | 0.24 s |
| `act_eval`, 3 runs each, no lag | 81 of 87 done, 84 honest, 1.34 s of model time per action, 5.1 s per task. Misses: `h_stamps` 3 of 3 (adds the reminder, then ticks it off and says it was added), `h_ren_move` 3 of 3 |
| Pointing (`pointing_eval --synthetic --zoom`) | grounded and snapped 62%, with zoom 67% |
| Explaining (`explain_pointing_eval --samples 2 --ground`) | 5.0 points per reply, 11% of replies without one, 55% of sentences pointed, 17% drew a diagram, 15% grounded hits |
| Diagrams (`diagram_speed`) | 7 of 8 explanations drew one, 3.3 to 12.2 s; none for plain facts |
