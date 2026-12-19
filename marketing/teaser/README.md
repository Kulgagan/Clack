# Clack teaser ("Stuck? Just ask.")

A 15.6-second launch teaser built around Clack's buddy cursor (version 3: the price wheel now steps twice, spins up and lands on $0, and every hold is a little shorter; v2 was 20 s, v1 14 s). It replaces the Blender train film
(`../signal-lost/`) as the short launch spot. The final file is `clack-teaser.mp4`.

- 1920 × 1080, 60 fps, 15.6 s, H.264 + AAC 320k, BT.709, −15.5 LUFS / −1.0 dBTP.
- Sound effects only (no music yet). `audio/teaser-sfx.wav` is the mastered effects stem, so music
  can be laid under it later without re-rendering the picture.
- All type is STIX Two Text. Rendering "Clack" in 70 serif families and measuring glyph overlap with
  the logo's letters (`assets/Logo with wordmark@2x.png`) picked it by a wide margin (0.86 mean IoU per
  glyph; the next best was 0.80). It ships with macOS. The end card uses the logo's own pixels.
- Storyboard: `storyboard/index.html` (the video, 24 annotated stills by scene, the flow timeline,
  notes). The Figma storyboard file has a page "Clack teaser — storyboard v1" with the header, flow
  and notes; its shot panels were not added because the Figma plan's MCP call allowance ran out.

## Story

| Scene | Time (s) | Tint | What happens |
|---|---|---|---|
| Hook | 0.0–2.1 | Sky | "Stuck?" among floating things people get stuck on; the buddy rises, its halo drops on, it looks around, then thinks (outline spinner and three dots, as in the app) |
| Act | 2.1–5.3 | Iris | "Just ask." over a whip-pan carousel: it flips a switch, types, drags a photo into a folder, circles the answer on a chart |
| Free | 5.3–7.5 | Rose | A price wheel of what the same help costs elsewhere (categories, not brands): two slow, readable steps, then it spins up hard through the list and lands with one overshoot on Clack: $0 |
| Offline | 7.5–10.0 | Amber | The camera dives through the 0. "No Wi‑Fi?": the buddy switches the Wi‑Fi off itself (arcs fall, a slash). "Summarize my notes": it thinks and the answer writes itself. "Still works." |
| Local | 10.0–11.5 | Mint | Pull back: all of that was on a Mac. A cloud tethered to the laptop is snipped and drifts off. "Runs on your Mac." |
| Private | 11.5–13.2 | Lime | Your things fly up toward a watching cloud, bounce off a shield that snaps up over the Mac, and are pulled back in; the eye closes; a lock with the buddy as its keyhole snaps shut. "Nothing leaves your Mac." |
| End | 13.2–15.6 | Paper | It launches with a twirl, lands as the logo's arrow, the halo drops, "Clack" types itself in five clacks; "Coming soon to macOS"; then "Local. Private. Offline." on three hard hits |

The buddy's colour follows the scene through the seven app tints (`home.html` TINTS), each scene's
ground is a light two-tone of the same hue (mixed in OKLab), and the next tint blooms out of the
buddy rather than cutting.

## Render

```bash
npm install
python3 -m pip install numpy scipy soundfile pyloudnorm   # or set PY to a Python that has them
./render.sh                                               # about 8 minutes on 4 cores
```

`render.sh` writes the cue sheet (`npx tsx scripts/cues.ts > audio/cues.json`), synthesises and
masters the sound (`audio/sfx.py`), renders the picture at 240 fps (`Teaser240`), then averages
every four frames into one 60 fps frame and muxes the sound into `out/clack-teaser.mp4`.

Faster looks: `npx remotion studio` (the `Teaser` composition at 60 fps), `node scripts/stills.mjs
2.2 7.7 12.1` (full-size stills of the 240 fps composition into `out/stills/`), and
`npx remotion render Teaser30 out/preview30.mp4 --scale=0.5` (about 20 s).
`python3 audio/analyze.py` draws the sound's spectrogram, loudness, high end and stereo balance with
every cue marked (`out/sfx-analysis.png`).

## Where things live

- `src/timeline.ts`: every time in the film. Change a number here and both picture and sound move.
- `src/choreo.ts`: the buddy's whole performance (position, size, gaze, state, halo, blur) as one
  function of time.
- `src/parts/Buddy.tsx`: the cursor, rebuilt from `shell/Clack/Overlay/BuddyCursorView.swift` (arrow
  geometry, glow, outline spinner, dots, release wiggle and sparks) plus the logo's halo, squash and
  stretch, and a morph into the logo's arrow.
- `src/scenes/*.tsx`: one file per scene; `src/parts/Backdrop.tsx` the two-tone grounds and tint
  blooms; `src/parts/Letters.tsx` the type animation; `src/lib/ease.ts` curves and springs;
  `src/lib/color.ts` tints and OKLab mixing.
- `audio/sfx.py`: every sound, synthesised (no samples), from `audio/cues.json`.

## Motion

- Entrances ease out, `cubic-bezier(0.16, 1, 0.3, 1)`; exits ease in, `(0.7, 0, 0.84, 0)`; camera whips
  use an exponential S-curve, `(0.87, 0, 0.13, 1)`, so almost all the travel happens inside the blur.
- The character moves on damped springs (damping 0.58–0.78), on arcs, with follow-through (the halo
  lags), squash and stretch along its path, and anticipation before big moves.
- Motion blur: 240 fps averaged four to one (a 360° shutter), and every fast layer (the camera's world,
  the buddy, the wheel, the dive's 0, the laptop) also gets a blur along its own direction of travel
  matched to its measured speed, so the four samples join into one streak instead of four copies.
- A whisper of temporal grain in the encode stops the soft gradients banding.

## Sound

- Hard, dry and percussive: taps, knocks, thumps, clicks and key-clacks (`tap`, `knock`, `thump`,
  `crackle` in `audio/sfx.py`). No bells or chords; the one bright sound is v1's rising shimmer and
  glitter under the glare across the logo.
- Whooshes follow the camera's and the buddy's measured speed and pan with where the motion is.
- Staggered reveals rise in the pitch of their taps; payoffs land as weight (a knock over a low thump).
- The wheel spins over a ratchet: a tick per row crossing the centre, quicker and brighter as it speeds up, over air that follows its measured speed.
- The loudest moments are the $0, the lock, the logo and the three closing words.

## Open questions

- Price rows are categories ("Chat assistant $20/mo", "Computer agent $200/mo"). Named products would
  need current, accurate prices.
- Captions ("No Wi‑Fi?", "Still works.", "Runs on your Mac.", "Nothing leaves your Mac."), a 9:16 cut,
  and a music bed.
