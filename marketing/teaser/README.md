# Clack launch film ("Everything happens on your Mac")

`clack-launch.mp4`: 18 s, 1080 × 1920, 60 fps, H.264 + AAC, −14 LUFS / −1 dBTP. This is the one to post on
Instagram Reels. Version 5, a complete redesign: one unbroken camera move, ray-traced in Blender, with
sound cut from real recordings. No cuts, no flashes, no impact frames.

`clack-launch-wide.mp4`: the landscape film, 1920 × 1080, for YouTube, X, the site or a talk. Same story, clock,
light and sound, but every scene is laid out again for the wide frame. It is not a crop.

`clack-launch-sfx.wav` and `clack-launch-wide-sfx.wav` are the mastered effects on their own, so music can go
under them later without rendering again. `storyboard/index.html` is the storyboard, with a still for every beat.

## Story

Words and controls rise out of a softly lit wall and sink back into it. In the end the wall turns out
to be a Mac's screen, and the lid closes: *clack*.

| Time (s) | Colour | What happens |
|---|---|---|
| 0.0–1.6 | Stone | "Stuck?" and a waiting wheel that keeps getting slower. The cursor drops in past the lens and rolls through the wheel, whose twelve capsules fuse into its halo |
| 1.6–5.6 | Ember, Iris | "Just ask.": it turns on Dark Mode, types a note, circles the rain in a diagram, answers a message |
| 5.6–10.2 | Iris, Mint | A drum of what this help usually costs (categories, not brands): two slow steps, one hard spin, and it settles on Clack, $0 |
| 10.2–12.7 | Mint, Dusk | The $0 row turns into the Wi-Fi switch. Off it goes, the arcs drop, evening falls. "Works offline." |
| 12.7–15.2 | Dusk | The camera pulls back: it was all on a Mac's screen. "Nothing leaves your Mac." The lid closes |
| 15.2–18.0 | Morning | The logo rises out of the lid, a glare crosses it, "Coming soon to macOS", then Local. Private. Offline. |

What it shows is what the app does (see the main README): settings, Notes, drawing on the screen, drafting
replies, all on the device, with Wi-Fi off.

## Render

```bash
cd film
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt    # Blender comes as a Python module
export PY=$PWD/.venv/bin/python
$PY film.py --still 1.5 9.5 14.4 --w 540 --spp 12 --out out/             # a few stills, seconds each
./render.sh frames/                                                       # every frame, about 3 hours on 4 cores
./finish.sh frames/ ../clack-launch.mp4                                   # sound, grain, encode
```

For the landscape film, set `FORMAT=wide`:

```bash
FORMAT=wide ./render.sh frames-wide/
FORMAT=wide WAV=../clack-launch-wide-sfx.wav ./finish.sh frames-wide/ ../clack-launch-wide.mp4
```

In the code, `by(tall, wide)` marks every value that differs between the two: where words and cards stand, how
wide the price rows are, the cursor's path, the camera. In the wide mix each sound comes from where its object
stands on screen.

`render.sh` skips frames that exist, so it can be stopped and started. It renders even frames first, so at
the halfway point there is a complete 30 fps film. For a quick look at motion:
`$PY film.py --range 0 1080 --step 4 --fps 60 --w 270 --spp 5 --out out/`.

## Where things live (`film/`)

- `beats.py`: every time in the film. Picture and sound both read it, so change a number and both move.
- `film.py`: palettes, the price rows, the cursor's flight path, the camera, the laptop, and one `Film` class
  that builds the set and poses it for any moment.
- `kit.py`: colour, materials, type (HarfBuzz-shaped, each letter a solid), motion-blur baking.
  `geo.py`: the cursor, inflated from the logo's own outline.
- `ui/cards.html`: the four cards. `node ui/shoot.mjs` (needs Playwright) turns them into `assets/tex/`.
- `sound.py`: the score of effects. Every hit is a transient, a body and a low weight in one shared room; the
  weight is tuned to F throughout. The only synthesised parts are the air, that weight and the glare's shimmer.

## Credits

Recordings: 24 CC0 sounds from Freesound, listed with links in `film/samples/credits.json`. Studio light:
`studio_small_09` from Poly Haven, CC0. Type: STIX Two Text (the closest match to the logo's lettering) and
Inter, both SIL Open Font License 1.1.

---

# Earlier version (v4)

A 16.7-second launch teaser built around Clack's buddy cursor, cut for Instagram Reels (version 4:
9:16, impact frames, a deeper hit sound, a seamless loop; v3 was 15.6 s and 16:9, v2 20 s, v1 14 s).
It replaces the Blender train film (`../signal-lost/`) as the short launch spot.

- `clack-teaser-reels.mp4`: 1080 × 1920, 60 fps, 16.7 s, H.264 + AAC 320k, BT.709, −14 LUFS / −1 dBTP.
  
- `clack-teaser-wide.mp4`: the same film at 1920 × 1080 for YouTube or the site (`FORMAT=wide ./render.sh`).
- Sound effects only (no music yet). `audio/teaser-sfx.wav` is the mastered effects stem (of the 9:16 cut; the 16:9 cut pans a little wider), so music
  can be laid under it later without re-rendering the picture.
- All type is STIX Two Text. Rendering "Clack" in 70 serif families and measuring glyph overlap with
  the logo's letters (`assets/Logo with wordmark@2x.png`) picked it by a wide margin (0.86 mean IoU per
  glyph; the next best was 0.80). It ships with macOS. The end card uses the logo's own pixels.
- The storyboard page now shows v5; v4's is in the git history (commit a2addce). The Figma storyboard file has a page "Clack teaser — storyboard v1" with the header, flow
  and notes; its shot panels were not added because the Figma plan's MCP call allowance ran out.

### Story

| Scene | Time (s) | Tint | What happens |
|---|---|---|---|
| Hook | 0.0–2.2 | Sky | Frame one already reads "Stuck?" among floating things people get stuck on. The buddy rises; its halo drops on with the first impact frame; it looks around, then thinks (outline spinner and three dots, as in the app) |
| Act | 2.2–5.3 | Iris | "Just ask Clack." over a whip-pan carousel: it flips a switch, types, drags a photo into a folder, circles the answer on a chart |
| Free | 5.3–7.7 | Rose | A price wheel of what the same help costs elsewhere (categories, not brands): two slow, readable steps, then it spins up through the list (a little slower than v3) and lands with one overshoot on Clack: $0, on the biggest impact |
| Offline | 7.7–10.2 | Amber | The camera dives through the 0. "No Wi‑Fi?": the buddy switches the Wi‑Fi off itself (impact; arcs fall, a slash). "Summarize my notes": it thinks and the answer writes itself. "Still works." |
| Local | 10.2–11.7 | Mint | Pull back: all of that was on a Mac (its menu bar, still showing Wi‑Fi off, a dock and files fade in). A cloud tethered to the laptop is snipped and drifts off. "Runs on your Mac." |
| Private | 11.7–13.5 | Lime | Your things fly up toward a watching cloud, bounce off a shield that snaps up over the Mac, and are pulled back in; the eye closes; a lock with the buddy as its keyhole snaps shut (impact). "Nothing leaves your Mac." |
| End | 13.5–16.4 | Paper | It launches with a twirl, lands as the logo's arrow (impact), the halo drops, "Clack" types itself in five clacks; "Coming soon to macOS"; then "Local. Private. Offline." on three hard hits |
| Loop | 16.4–16.7 | Sky | The end card is pulled away and the first frame comes back; the sound's tail wraps onto the start, so the reel loops without a seam |

The buddy's colour follows the scene through the seven app tints (`home.html` TINTS), each scene's
ground is a light two-tone of the same hue (mixed in OKLab), and the next tint blooms out of the
buddy rather than cutting.

### Render

```bash
npm install
python3 -m pip install numpy scipy soundfile pyloudnorm   # or set PY to a Python that has them
./render.sh                          # 9:16 for Reels: out/clack-teaser-reels.mp4, about 10 minutes on 4 cores
FORMAT=wide ./render.sh              # 16:9: out/clack-teaser-wide.mp4
```

`render.sh` writes the cue sheet (`npx tsx scripts/cues.ts > audio/cues.json`), synthesises and
masters the sound (`audio/sfx.py`), renders the picture at 240 fps (`Teaser240`), then averages
every four frames into one 60 fps frame and muxes the sound. The format is a Remotion input prop
(`--props='{"format":"tall"}'`) or, for the Node scripts, `TEASER_FORMAT=tall|wide`; scenes place
things with `by(tall, wide)` from `src/format.ts`.

Faster looks: `npx remotion studio` (the `Teaser` composition at 60 fps), `node scripts/stills.mjs
2.2 7.7 12.1` (full-size stills of the 240 fps composition into `out/stills/`), and
`npx remotion render Teaser30 out/preview30.mp4 --scale=0.5` (about 20 s).
`python3 audio/analyze.py` draws the sound's spectrogram, loudness, high end and stereo balance with
every cue marked (`out/sfx-analysis.png`).

### Where things live

- `src/timeline.ts`: every time in the film. Change a number here and both picture and sound move.
- `src/choreo.ts`: the buddy's whole performance (position, size, gaze, state, halo, blur) as one
  function of time.
- `src/parts/Buddy.tsx`: the cursor, rebuilt from `shell/Clack/Overlay/BuddyCursorView.swift` (arrow
  geometry, glow, outline spinner, dots, release wiggle and sparks) plus the logo's halo, squash and
  stretch, and a morph into the logo's arrow.
- `src/parts/Impact.tsx`: the impact frames (negative, positive, focus lines, shake, zoom punch).
- `src/scenes/*.tsx`: one file per scene; `src/parts/Backdrop.tsx` the two-tone grounds and tint
  blooms; `src/parts/Letters.tsx` the type animation; `src/lib/ease.ts` curves and springs;
  `src/lib/color.ts` tints and OKLab mixing.
- `audio/sfx.py`: every sound, synthesised (no samples), from `audio/cues.json`.

### Motion

- Entrances ease out, `cubic-bezier(0.16, 1, 0.3, 1)`; exits ease in, `(0.7, 0, 0.84, 0)`; camera whips
  use an exponential S-curve, `(0.87, 0, 0.13, 1)`, so almost all the travel happens inside the blur.
- The character moves on damped springs (damping 0.58–0.78), on arcs, with follow-through (the halo
  lags), squash and stretch along its path, and anticipation before big moves.
- Motion blur: 240 fps averaged four to one (a 360° shutter), and every fast layer (the camera's world,
  the buddy, the wheel, the dive's 0, the laptop) also gets a blur along its own direction of travel
  matched to its measured speed, so the four samples join into one streak instead of four copies.
- A whisper of temporal grain in the encode stops the soft gradients banding.

### Impact frames

Six hits, each where something lands (`IMPACTS` in `src/timeline.ts`): the halo (small), the $0
(biggest), the Wi‑Fi switch, the lock, the logo landing (biggest), and "Offline." (small).

- A big hit is 2 negative frames, then 2 positive frames at 60 fps (67 ms in all). The negative is the
  picture in black and white, inverted, with its black lifted to the scene's own deep tint (so the
  $0 flashes in deep rose, the lock in deep green, the logo in ink), thin tapered focus lines and one
  ring around what was hit. The positive is white with forms in the tint. Small hits are 2 positive
  frames, no lines.
- Around it: a 2 % pull-back in the 120 ms before (anticipation), a zoom punch about the hit point
  that springs back, and a short shake (two or three swings, gone in about 120 ms).
- Every hit sits on a 30 fps frame boundary, so the 240→60 fps motion blur never mixes an impact frame
  with a normal one, and if Instagram converts the upload to 30 fps one negative and one positive
  frame survive.
- Frames this short are felt more than read: 1–2 frames at 24–30 fps mostly go unidentified, 3–4 are
  seen. The point is the jolt, timed to the sound.

### Sound

- Hard, dry and percussive: taps, knocks, thumps, clicks and key-clacks (`tap`, `knock`, `thump`,
  `crackle` in `audio/sfx.py`). No bells or chords; the one bright sound is v1's rising shimmer and
  glitter under the glare across the logo.
- Whooshes follow the camera's and the buddy's measured speed and pan with where the motion is.
- Staggered reveals rise in the pitch of their taps; payoffs land as weight (a knock over a low thump).
- The wheel spins over a ratchet: a tick per row crossing the centre, quicker and brighter as it speeds up, over air that follows its measured speed.
- The loudest moments are the $0, the lock, the logo and the three closing words.
- Impact hits (`impact_hit`): the same family as the thumps, built like a film hit. A breath in (noise
  and a sub rising for 0.15–0.2 s, cut dead on the frame), then a 1.5 ms crack, a punch dropping from
  300 to 96 Hz, a sub falling from 124 to 47 Hz (saturated so phone speakers still hear it), a slam of
  low-mid noise, a whump of dark air, and a short dark tail. Everything else ducks about 6 dB for
  ~0.4 s after the scene's own transient has gone through, so the hit has room.
- Mastered to −14 LUFS integrated, −1 dBTP (measured after limiting), where Instagram normalises;
  the tail past the last frame wraps onto the start so the loop has no seam in the sound either.

### Why it is built this way (Reels)

- The first three seconds decide it: the 3-second view rate is the gate, so frame one already shows
  readable text ("Stuck?"), and there is movement and a hit before 1 s. Two or more shots in the first
  five seconds, and the brand and the message together early ("Just ask Clack." at 2.5 s), without
  opening on a logo (Google's ABCDs; Meta reports brand and message in the first five seconds lift
  purchase intent).
- Several emotional peaks rather than one: each beat lands on a hit, and the strongest is saved for
  the end (peak-end; multiple peaks were linked to about 3x brand recall, an end peak to 2x).
- Free is shown as a category jump, not a discount: zero is a different kind of price (the zero-price
  effect, Shampanier, Mazar and Ariely 2007), and the wheel's anchors make it land.
- Arrows cue attention reflexively, and the buddy is an arrow: it leads the eye to every payoff.
- Safe zones: text and payoffs stay clear of the top ~250 px, the bottom ~420 px (caption, username,
  audio) and the right-hand buttons.
- Built to loop: the end hands back to the first frame, and rewatches count.
- Captioned throughout, so it works muted; designed for sound on, where most Reels are watched.

### Open questions

- Price rows are categories ("Chat assistant $20/mo", "Computer agent $200/mo"). Named products would
  need current, accurate prices.
- A music bed.
