# Phase 3 report: dictation and drafting

Date: 2026-11-23.

## What was built

- **Chords:** `ChordStateMachine` handles Fn+Control hold, double-tap for hands-free (stopped by the next press, Esc, 60 s of silence or 10 minutes total), the 220 ms tap rule, cancel on any non-modifier key, and rebinding from settings. Fn is only trusted from the Fn key itself (macOS also sets the flag for arrow keys).
- **Secure-field refusal:** the shell reads the focused element at chord down and refuses `AXSecureTextField` with a "Not in password fields" bubble, without recording. The brain refuses again if a dictate turn ever arrives for a secure field.
- **Live bubble** near the caret (`kAXBoundsForRangeParameterizedAttribute`; falls back to the mouse), fed by background partial transcriptions every 0.8 s.
- **Brain pipeline** (`dictation/flow.py`):
  1. Offline STT on release.
  2. Learned-vocabulary substitution.
  3. Near-silence guard.
  4. 2B cleanup for texts of 4+ words (`dictation/cleanup.py`; temperature 0.2, presence 0, max tokens 2x input + 20, 1.2 s timeout falls back to raw).
  5. Guards (`dictation/guards.py`): length bounds, wrappers, quoting, newlines, tags.
  6. Deterministic removal of leftover "um / uh", newline collapse, control-character strip, em dash replacement.
  7. `insert.text`.
- **Insertion** (`AX/TextInserter.swift`): AX first (set `kAXSelectedTextAttribute`, verified via the value). Otherwise paste: save every pasteboard item and type, write the text with the `org.nspasteboard.TransientType` marker (plus `ConcealedType`), post Cmd+V using the key code that types "v" in the current layout (TIS + UCKeyTranslate), and restore the pasteboard after 250 ms. Synthetic events carry the 0x51DE marker.
- **Learned vocabulary:** `EditWatcher` polls the value every 750 ms for 20 s and locates the inserted span by its surrounding context. The brain diffs word tokens and learns 1-to-1 replacements that are not case or punctuation changes and not among 46,982 common English words. The dictionary is used before cleanup (whole-word, case-insensitive) and as `{VOCAB}` for the cleanup prompt; it is editable in Home > Dictation.
- **Drafting:** `[TYPE]...[/TYPE]` from talk mode becomes `insert.text{purpose:"draft"}` into the element focused at turn start. Multi-line drafts are pasted (never AX). In terminals (Terminal, iTerm2, Warp, Ghostty, kitty, Alacritty, Hyper) newlines are collapsed anyway.

## Measurements (`bench/dictation_eval.py`)

The doc's set is 20 utterances recorded by the owner. None exist yet, so the eval ran on a stand-in set: 20 scripted utterances with fillers and false starts, spoken by Kokoro.

| Metric | Result | Target |
|---|---|---|
| WER, raw Parakeet transcript | 7.7% | |
| WER, after cleanup + guards | **2.1%**, then **1.3%** with the filler pass | cleaned WER <= raw WER |
| Words added by cleanup | **0** | 0 |
| Cleanup accepted by the guards | 20 / 20 | |
| STT (offline pass) median | 128 ms | |
| Cleanup (2B) median | 253 ms | |
| Release to text ready (STT + cleanup) median | **381 ms** (463 ms in a re-run while the Mac was swapping) | 0.8 s |

Two utterances kept a sentence-initial "Um," after cleanup; the deterministic filler pass added afterwards removes it (unit tested), which took the cleaned WER from 2.1% to 1.3% in the re-run. The remaining errors are recognition mistakes ("you uh merge" heard as "you unmerge").

The insertion itself (AX or paste) is not included in the measured time; it runs in the shell and typically takes a few milliseconds (AX) or about 250 ms until the pasteboard is restored (paste happens immediately).

## Deviations

- Partials come from background re-transcription instead of `transcribe_stream` (Phase 0).
- The doc does not ask for removing fillers deterministically; it was added because the 2B sometimes leaves "Um," and removing filler tokens cannot add words.

## Manual acceptance checks (owner)

1. Dictate (hold Fn+Control) into Notes, TextEdit, a Safari text area, a Chrome text area, Slack or Discord, the VS Code editor and Terminal. In Terminal, dictating "list files new line" must not run anything (newlines are collapsed).
2. Record 20 utterances with reference text as `bench/fixtures/dictation/<name>.wav` + `<name>.txt` (gitignored) and run `bench/dictation_eval.py`: expect 0 added words and cleaned WER <= raw WER.
3. Check Home > Debug for the release-to-insert median (target 0.8 s).
4. Dictate a name it gets wrong, fix the word yourself within 20 seconds, then dictate it again: the corrected spelling should appear (and in Home > Dictation).
5. In a mail or message field, hold Control+Option and say "reply saying I can make Thursday": a draft is typed into the field.
