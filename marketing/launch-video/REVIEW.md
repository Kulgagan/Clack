# Review: Clack launch film v2 (36 s, 1920x1080, 30 fps)

## Creative calls
- Built storyline 1 ("the buddy's tour", STORYLINES.md) without stopping, since the file was asked for.
  Not built: "before and after" (cluttered tabs vs one pointed answer) and "type carries it" (kinetic serif lines on a beat).
- Copy, all brief: "Your cursor / just got a buddy", "Talk, and it types for you", "Ask, and it shows you",
  "Anywhere on your screen"; end card uses the owner's words verbatim: "completely free, local, and private",
  "coming to macOS". No voiceover.
- Real product details, taken from the code: default chords (talk ctrl+option, dictate fn+ctrl), the buddy's arrow
  geometry, glow, thinking dots, outline spinner, speaking waves and release sparks (BuddyCursorView.swift), the
  bubble's "Listening..." / "Transcribing..." (TurnController.swift), filler removal in dictation cleanup
  (dictation/guards.py), rough.js marks with overlay.html's settings, the 7 buddy tints (home.html), brand paper,
  ink, dot grid and New York serif (Brand.swift).
- The windows the buddy works over (Notes, a diagram viewer, code, chart, map, mail) are stand-ins for third-party
  apps, not Clack UI. The colour change per app is a montage of the buddy.color setting, not several buddies at once.
- The logo is cut from assets/Logo with wordmark@2x.png; the end card restages clack-logo-animation.mp4 (wordmark
  first, then the haloed cursor clacks into it) and uses that file's own sound, peak placed one frame after the bump.

## Measured vs looked at
- `check` passes. Kept warnings: live bubble words ("um move the demo...", "how does rain actually form?") are
  shorter than the read floor because they arrive word by word as spoken; "Listening..." is a 0.4 s state; the
  Notes title bar text is window chrome.
- Looked at: beat sheet, the three seams, the phone sheet, plus spot frames at every beat.
- Sound was placed from measured peaks (`hyperframes audio`), not heard. No music bed: the HeyGen catalog needs a
  sign-in; the film carries clicks, key presses, sparkles, whooshes and the logo sting only.

## Weakest shot
- The six-window overview (about 24.9-29 s): the windows read small and the paper between them is empty. With more
  time: tighter grid, larger windows, and a slower final hop.

## Fonts
- New York and SF are Apple system fonts copied from /System/Library/Fonts for the local render only.

## v2 (owner asked for real Clack screens, smoother screens and sound)
- Real screens: the diagram panel is Clack's own shell/Clack/Resources/web/diagram.html (load(still) + focus(id),
  water-cycle layout from bench/results/diagrams/20261125-0146/06.json), and the Home window is
  brain/clack_brain/home/home.html Settings (Appearance + Hotkeys) with a mocked /api/state, one capture per buddy
  colour. Both were rendered with the HyperFrames chrome-headless-shell at 3x / 2x into assets/clack/. Buddy tip
  positions come from diagram.focus() itself.
- Removed the stand-in apps (code, chart, map, mail). Dictation still lands in a Notes-style window (a third-party app).
- Sound: a generated ambient pad bed (three chords, assets/sfx/pad-*.wav) crossfades under the whole film; SFX got
  fades; swatch clicks alternate two levels; a soft chime when the diagram opens. Mix normalised to -17 LUFS,
  -1.4 dBTP after render (ffmpeg loudnorm). Measured, not heard.
- Motion: root data-motion-blur="on"; whips eased with power2 and longer.

## v3 (owner: the pop sparkle was too loud and abrupt)
- The owner had already removed sfx-release-2 (15.17 s). The two remaining sparkle.mp3 clips now play
  assets/sfx/sparkle-soft.wav, made from sparkle.mp3 with ffmpeg: trimmed to its onset, 85 ms linear swell (was a 5 ms
  snap), 300 Hz-4.2 kHz band (centroid 5.5 -> 4.6 kHz), a short diffuse echo tail, a 0.9 s fade-out.
  sfx-pop-soft (was sfx-pop-sparkle) starts 0.92 s so it blooms with the buddy's scale-in; sfx-release-1 starts 8.64 s.
- Levels, raw render: opening hit ~2 dB over the pad (was 11 dB), release ~3.5 dB over (was 10 dB).
- Mastering changed: linear +10.4 dB plus a 4x-oversampled peak limiter (only the two key presses and the logo sting
  touch it) instead of ffmpeg loudnorm. loudnorm had fallen back to dynamic mode and rode the gain, pumping the
  pad 4-5 dB after each hit. Final: -17.0 LUFS, -2.2 dBTP. Picture is unchanged from v2 (PSNR 59 dB). Measured, not heard.

## v4 (owner: the cursor glitched to the top right while explaining the water cycle; owner removed audio)
- Owner removed the three pad beds, both soft sparkles and sfx-whip-2 in Studio; kept as is.
- Cause: CK.path moved cursors from an onUpdate callback. When the preview re-syncs a scene timeline it seeks with
  callbacks suppressed, so the buddy kept its scene-start spot (1596,416, top right) until the next flight began
  (reproduced in the preview at 19.41-19.82 s). The same bug froze the hook cursor for the first 3 frames of the render.
- Fix: CK.path is now a real tween property (a small registered GSAP plugin, ckPath), drawn on every render. Tested in
  the preview: positions after suppressed re-syncs and backward seeks match exactly (0.00 px) in hook, dictate and point;
  real-time playback matches frame-accurate seeks.
- The Condensation -> Precipitation hop bends 0.04 instead of 0.2, so the buddy no longer dips under the caption.
- Master unchanged (+10.4 dB, limiter): with the bed gone the file is -17.8 LUFS, -2.3 dBTP; every remaining hit is
  exactly as loud as in v3. Picture differs from v3 only at 0.03-0.10 s (cursor no longer stalls) and 21.47-21.77 s.
