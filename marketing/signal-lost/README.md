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
