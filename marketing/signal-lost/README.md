# Signal Lost: Clack launch film

A 51.8 s, live-action-style launch film. A creator ident plays on a station billboard; then an express tears
through and reveals Clack on the same billboard;
titles say what it does; a night train enters a tunnel and loses Wi-Fi, and Clack keeps working because every
model runs on the Mac. Outside in the rain, the express bursts out of a tunnel and is gone; "Offline." punches
out of the black, dead centre, and the cursor clacks into the wordmark.

- Storyboard (Figma): https://www.figma.com/design/gEdbGv2RmhJg0MeNXzzDJu
- Format: 2.39:1 letterbox, 24 fps, no narrator. The only voices are the user and Clack's spoken answer.
- Look: the green of fluorescent tubes on white tile, carried through the whole film by the grade.

## Cut v2

| # | Time | Shot | Sound |
|---|---|---|---|
| 0 | -0:01.4–0:00.7 | The same station, empty, before the train: the creator ident plays on the billboard (its white frames light the hall) and fades to black; a third of a second later the train is in | The ident, played by the screen into the tiled hall; the express rising out of the tunnel on the left as it ends |
| 1 | 0:00–0:05 | Station, locked off, square to the track: an express whips past for two seconds; the black screen across the tracks now says Clack; the camera pushes into it | The hall's hum, the express (doppler, axles over joints, wind); as the screen is revealed, a big breaker thrown, echoing off the hall's far ends a beat apart, with the score's reveal hit |
| 2 | 0:05–0:09 | Titles (Remotion): the cursor writes "Ask out loud." / "It answers." / "And points." / "Anywhere.", then app screens fly in and the last lands as the laptop's screen | The groove; a hit as each line lands; whips |
| 3 | 0:09–0:12 | Pull back from the screen into the carriage | Carriage, rain, the score creeping up |
| 4 | 0:12–0:14 | Tunnel: window lights snap to black. Insert: Wi-Fi icon empties. "No signal." glitches over | Braam, tape stop to silence, glitch |
| 5 | 0:14–0:17 | Macro: fingers press ⌃ ⌥ ("HOLD ⌃ ⌥ and ask.") | One crisp "clack" |
| 6 | 0:17–0:29 | Rack focus keys → screen. The question; the buddy flies to Evaporation, Clack answers | User VO, Clack voice, heartbeat, chords |
| 7 | 0:29–0:36 | OTS: fn ⌃ dictation ("HOLD fn ⌃ and speak.") | Key press, typing, the tick |
| 8 | 0:36–0:39 | Train exits the tunnel | The drop |
| 9 | 0:39–0:43.5 | The city through the window under the titles: "No Wi-Fi." / "No cloud." / "Everything runs on your Mac." / "Free." "Private." | A hit under each title |
| 10 | 0:43.5–0:47.6 | Outside at night, side-on and locked off (s09): rain, a floodlit tunnel portal, a town in the valley; the express bursts out on the downbeat, crosses the frame in 1.7 s and is gone; "Offline." is cut out of black over the empty, rainy scene, dead centre, and closes to black | The groove drops out for the rain and a snare roll; the tunnel boom and the drop again as it comes out; the pass, the pantograph's arcs; a last hit on "Offline.", ringing out over a drone that carries through the black into the card |
| 11 | 0:47.6–0:50.4 | End card: the wordmark, the cursor clacks in, "for macOS" | The drone swells into the clack and the last hit, D major |

Times are on the edit clock, whose 0 is s00's first frame; the film starts 1.375 s before it, on the pre-roll, so it
runs 1243 frames, 51.79 s (film time = edit time + 1.375 s).

Script v1 (the first cut, 50 s) opened on rain on the window (s01) and a push in on the laptop (s02), with
supers over s08; v2 replaces those with the station, the titles and s02b, and moves the supers into the Drop.

## Layout

- `screens/`: the laptop screen textures. `screen.html` renders the real Clack diagram captures
  (from `../launch-video/assets/clack/`) inside a macOS-style desktop. `node shoot.js` writes `screen-*.png`.
- `blender/previz.py`: builds the train carriage, laptop, hands, rain and city, then renders the shots.
  It needs Blender as a Python module (`pip install bpy==5.3.0`, Python 3.13):

  ```bash
  /opt/blender/bin/python blender/previz.py                 # all shots, 1280x536, 32 samples
  /opt/blender/bin/python blender/previz.py s04 --samples 64 --res 1920x804
  ```

  `--save` writes `blender/signal_lost.blend` (git-ignored; the script regenerates it).
- `storyboard/panels/`: the previz frames used in the Figma storyboard.

Fonts come from `../launch-video/assets/fonts/` (Apple system fonts, local render only).

## Production (the real film)

Everything is regenerated from code; renders, image sequences and the mix are git-ignored.

1. **Screen UI**: `screens/anim.html` is the laptop screen for the whole film (Preview with the lecture slides,
   the Clack buddy, live transcript, captions, Notes dictation), deterministic in time.
   `node screens/seq.js shot main 4.0 672` writes `screens/seq/main/` (the texture the 3D laptop plays).
   `node screens/seq.js clip wifi 9.25 18` shoots the Wi-Fi patch for the s03 insert.
2. **3D shots**: `blender/prod/shots.py` builds and renders each shot (carriage, exterior, rain, rigged
   passenger, laptop). `blender/render_all.sh` renders all eight at 1920x804, resumable, into `renders/sNN/`.
   Preview a frame: `/opt/blender/bin/python blender/prod/shots.py shot=s05 preview=1 frames=200`.
   On several machines: `blender/remote_render.sh s05 1 144` sets up a fresh machine, renders that range and
   encodes it to `transfer/s05_1-144.mp4` (10-bit 4:4:4, ~50 dB against the PNGs); every random choice is
   seeded, so ranges from different machines cut together. `post/collect.sh` fetches the
   `claude/signal-lost-render-*` branches the workers push and unpacks them into `renders/sNN/`.
3. **The station (s00)**: `blender/prod/station.py` builds the tiled station, the billboard and a four-car
   express at 37 m/s, and renders 120 frames with motion blur (`range=1-120` into `renders/s00/`, resumable;
   `preview=1 frames=40` for a look). `remote_render.sh s00 1 40` splits it across machines like the others.
   **The pre-roll (s00i)**: `station.py pre=1` renders the same scene at station frames -32..16 with the creator
   ident (`blender/assets/ident.mov`, its frames extracted to `assets/ident/` and cropped to the screen's 2.39:1)
   swapped onto the billboard frame by frame: 49 frames into `renders/s00i/` (about 35 s a frame on 4 cores;
   `remote_render.sh s00i 1 49`). Its frame k is station frame k - 33; the ident's frame i is on the screen at
   station frame i - 42, so its fade to black ends eight frames before the nose comes in.
   **s02b** (the pull back from the screen) is a shot in `shots.py`.
   **The tunnel exit (s09)**: `blender/prod/portal.py` builds its own night exterior (a skewed concrete portal
   with a floodlight, the hill, the line on an embankment with catenary, a valley town, rain and haze) and
   renders the station's express, three cars at 50 m/s, out of the tunnel: 98 frames into `renders/s09/`
   (`range=`, resumable; `preview=1 frames=40,76` for a look; about 2 minutes a frame on 4 cores).
4. **Titles and overlays (Remotion)**: `motion/` is a Remotion project. `cd motion && npm install && node render.mjs
   Open NoSignal KeysAsk KeysDictate Drop Offline` writes `screens/seq/<Id>/` (Open is opaque; the others are RGBA
   overlays). Open continues the station's push from `motion/public/plates/s00_end.png` (s00 frame 120) and
   lands on `plates/s02b_start.png` (s02b frame 1), so both cuts are seamless. `render.mjs Billboard4K --still`
   makes the billboard's image (`blender/assets/billboard_clack.png`).
   Also: `python3 post/wifi_insert.py` (LCD macro -> `renders/s03w/`), `node screens/seq.js page endcard.html
   endcard 0 68` (dark end card). `python3 post/check_centre.py` measures where the "Offline." knockout's letters land
   against the centre of the picture (its ink box is centred to within half a pixel).
5. **Voices**: Clack is Kokoro `af_heart` (as shipped in the app); the passenger is Kokoro `af_nicole`
   (`audio/vo/`). The live transcript's word times in `anim.html` follow the passenger's voice.
6. **Sound**: `post/sound.py` synthesises the express through the station (a line source along the rail with
   doppler-shifted motors, the nose's pressure wave, car-gap wind, every axle over the joints, the tiled hall),
   and the train, tunnel, rain, room and foley from the shots' speed and tunnel timeline on the story's clock,
   spliced onto the cut; then the titles' whips, the glitch, the key hints' ticks and the logo sting (stems in
   `audio/mix_stems/`). `post/music.py` writes the score (`audio/music.wav`): a synthesised hybrid action cue in
   D minor at 133⅓ BPM, on a grid (bar n = 4.8 + 1.8 n s) that puts the logo's reveal, the tunnel exit (37.2 s),
   the express out of the second tunnel (44.4 s) and "Offline." (46.2 s) on downbeats. A reveal hit when the train
   has gone, a groove under the titles with a hit as each line lands, a tape stop into silence when the Wi-Fi dies,
   a heartbeat when Clack answers on device, the drop on the tunnel exit with a hit under each title, a snare roll
   over the rain outside, the drop again for the express, a last hit on "Offline." that rings out over a low
   drone through the black and swells into the clack on the card (no gap: the open fifth resolves to D major).
   Clack's reveal on the billboard is a big breaker switch (two CC0 recordings from freesound.org, credited in
   `audio/sfx/README.md`) on the downbeat, sent back by the hall's two ends one beat apart, duller each time.
   The exterior's sound follows `portal.py`: the express rising in the bore, the tunnel boom, the pass as a line
   source 57 m away with doppler, the axles over the joints, the arcs, the wake, the rain. `post/remix.py` ducks
   the score under the voices, balances and masters to `audio/mix.wav` (-16 LUFS, -1.5 dBTP, 51.79 s). Score and
   sound are written on the edit clock; the sound's film stems start with the film, 1.375 s before its 0 (the ident,
   played by the billboard into the hall; the express held in the tunnel while it plays and rising out of it, from
   the left, as it ends), and the score waits silent through the pre-roll.
   Run these with a Python that has numpy + soundfile (e.g. `/opt/kokoro/venv/bin/python`).
7. **Cut, grade, encode**: `python3 post/assemble.py` -> `signal-lost.mp4` (1920x1080, 2.39:1 letterboxed).
   `--draft` makes a half-size cut with placeholders for shots not rendered yet; `--stills --frames 40,200`
   writes graded stills. The grade: per-shot exposure and warmth, halation, bloom, vignette, then the film's
   green (a little desaturated, teal-green shadows, green mids, cream highlights, a soft S-curve) and grain.

8. **Preview, measure (ffmpeg)**:
   - `python3 post/preview.py` builds the cut in about a minute with one ffmpeg filter graph (the sequences
     concatenated, the overlays laid in at their frames, the look as a LUT, the letterbox, the mix) ->
     `signal-lost-preview.mp4`, for timing and sync; no halation or grain.
   - `python3 post/look_lut.py` bakes the film's look into `post/look.cube` (33^3, sRGB), exact to within about 1/255
     of the grade's own: `ffmpeg -i in.mp4 -vf lut3d=file=post/look.cube:interp=tetrahedral out.mp4`, or any editor.
   - `python3 post/analyze.py [film.mp4] [--ref master.mp4]` measures the film against the edit -> `renders/report/`:
     loudness and true peak (ebur128), silences, every cut where the edit has one and none at the two seamless joins
     (scdet), black and frozen picture, levels and broadcast range (signalstats), colour tags, a sound onset on each
     hit with its offset and level jump, the ident's sound against its own file (envelope cross-correlation),
     SSIM/PSNR against a reference; plus a spectrogram, waveform, levels-over-time
     plot and a one-frame-a-second contact sheet. `python3 post/analyze.py seams s00 40,80` checks that a shot
     rendered in chunks cuts together (SSIM of consecutive frames at the chunk boundaries against their neighbours).
   - Encodes convert RGB to YUV with the BT.709 matrix they are tagged with (`scale=out_color_matrix=bt709`); left to
     its default, ffmpeg uses BT.601 and saturated greens come back about 16% weaker.
   - The web copy (50 MB; SSIM 0.975 / PSNR 44.6 dB against the master): `ffmpeg -i signal-lost.mp4 -c:v libx264
     -preset slow -crf 21 -tune film -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv
     -c:a copy -movflags +faststart signal-lost-web.mp4`.

| Edit | Source | Frames | Edit time |
|---|---|---|---|
| s00i the station, the ident on the billboard | renders/s00i 1-49 | 49 | -0:01.375 |
| s00 the station | renders/s00 17-120 | 104 | 0:00.67 |
| Titles | screens/seq/Open | 96 | 0:05.0 |
| s02b pull back from the screen | renders/s02b | 72 | 0:09.0 |
| s03 tunnel | renders/s03 | 30 | 0:12.0 |
| Wi-Fi insert (+ No signal) | renders/s03w | 18 | 0:13.25 |
| s04 ⌃⌥ macro, train stops (+ HOLD ⌃ ⌥) | renders/s04 | 72 | 0:14.0 |
| s05 the question and Clack's answer | renders/s05 | 288 | 0:17.0 |
| s06 fn⌃ dictation (+ HOLD fn ⌃) | renders/s06 | 168 | 0:29.0 |
| s07 out of the tunnel | renders/s07 1-72 | 72 | 0:36.0 |
| s08 the city (+ the Drop titles) | renders/s08 1-108 | 108 | 0:39.0 |
| s09 the express out of a tunnel (+ Offline.) | renders/s09 1-98 | 98 | 0:43.5 |
| End card | screens/seq/endcard 1-68 | 68 | 0:47.58 |

The film starts on the pre-roll, `PRE = 33` frames before the edit's frame 1 (`HEAD = -PRE` in `post/assemble.py`).
Overlays (RGBA, edit frames): NoSignal 330-347, KeysAsk 375-428, KeysDictate 699-758, Drop 937-1044,
Offline 1110-1142.

The two sound effects in `audio/sfx/` are CC0 (freesound.org; authors in `audio/sfx/README.md`).

Remotion is free for individuals and companies of up to three people; larger companies need a company licence
(remotion.dev/license).
