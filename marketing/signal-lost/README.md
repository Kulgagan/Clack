# Signal Lost: Clack launch film

A ~50 s, live-action-style launch film. A night train enters a tunnel and loses Wi-Fi.
Clack keeps working because every model runs on the Mac.

- Storyboard (Figma): https://www.figma.com/design/gEdbGv2RmhJg0MeNXzzDJu
- Format: 2.39:1 letterbox, 24 fps, no narrator. The only voices are the user and Clack's spoken answer.

## Script v1 (agreed)

| # | Time | Shot | Sound |
|---|---|---|---|
| 1 | 0:00–0:04 | ECU rain on a night train window, city bokeh behind | Rumble, rain, drone |
| 2 | 0:04–0:08 | Push in on laptop, hands, coffee; dense diagram on screen | Rumble, keys |
| 3 | 0:08–0:10 | Tunnel: window lights snap to black. Insert: Wi-Fi icon empties | Whump, tunnel roar |
| 4 | 0:10–0:13 | Macro: fingers press ⌃ ⌥ | One crisp "clack" |
| 5 | 0:13–0:24 | Rack focus keys → screen. "What does this part actually do?" Buddy flies to Evaporation, Clack answers | User VO, Clack voice |
| 6 | 0:24–0:31 | OTS: fn ⌃ dictation, mumble becomes a clean sentence in Notes | Key press, typing |
| 7 | 0:31–0:36 | Train exits the tunnel, sodium light sweeps the carriage | Roar releases, music swells |
| 8 | 0:36–0:44 | Supers over laptop profile: "No Wi-Fi. No cloud." / "Everything runs on your Mac." / "Free. Private. Offline." | Music, rain |
| 9 | 0:44–0:50 | End card: existing logo animation, "Clack, for macOS" | Logo sting |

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
3. **Insert, card, supers**: `python3 post/wifi_insert.py` (LCD macro -> `renders/s03w/`),
   `node screens/seq.js page endcard.html endcard 0 144` (dark end card),
   `node screens/seq.js supers supers.html supers 0 168` (titles over s08).
4. **Voices**: Clack is Kokoro `af_heart` (as shipped in the app); the passenger is Kokoro `af_nicole`
   (`audio/vo/`). The live transcript's word times in `anim.html` follow the passenger's voice.
5. **Sound**: `post/sound.py` synthesises the train, tunnel, rain, room and foley from the shots' speed and
   tunnel timeline and places the voices and the logo sting (stems in `audio/mix_stems/`);
   `post/music.py` writes the score (`audio/music.wav`): a synthesised hybrid action cue in D minor at 133⅓ BPM,
   on a grid that puts the tunnel exit (33.2 s) and the cut to black (44.0 s) on downbeats. It tape-stops into
   silence when the Wi-Fi dies, comes back as a heartbeat when Clack answers on device, and drops on the tunnel
   exit with a hit under each super. `post/remix.py` ducks the score under the voices, balances, and masters
   to `audio/mix.wav` (-16 LUFS, -1.5 dBTP).
6. **Cut, grade, encode**: `python3 post/assemble.py` -> `signal-lost.mp4` (1920x1080, 2.39:1 letterboxed).
   `--draft` makes a half-size cut with placeholders for shots not rendered yet.

| Edit | Source | Frames | Film time |
|---|---|---|---|
| s01 rain ECU | renders/s01 | 96 | 0:00.0 |
| s02 push in on laptop | renders/s02 | 96 | 0:04.0 |
| s03 tunnel | renders/s03 | 30 | 0:08.0 |
| Wi-Fi insert | renders/s03w | 18 | 0:09.25 |
| s04 ⌃⌥ macro, train stops | renders/s04 | 72 | 0:10.0 |
| s05 the question and Clack's answer | renders/s05 | 288 | 0:13.0 |
| s06 fn⌃ dictation | renders/s06 | 168 | 0:25.0 |
| s07 out of the tunnel | renders/s07 | 120 | 0:32.0 |
| s08 the city, supers | renders/s08 | 168 | 0:37.0 |
| End card | screens/seq/endcard | 144 | 0:44.0 |
