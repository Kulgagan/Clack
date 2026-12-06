#!/bin/bash
# Render frames <first>..<last> of one shot on a fresh cloud machine and hand them back as one near-lossless
# video (H.264 10-bit 4:4:4, CRF 10: ~48 dB PSNR against the 16-bit PNGs, ~0.1 MB a frame).
#
#   marketing/signal-lost/blender/remote_render.sh s05 1 144
#
# Sets up what git does not carry (each step is skipped when already done): Blender as a Python module,
# the CC0 Poly Haven textures/HDRIs, the passenger (built from the MakeHuman base mesh in git), and the
# laptop screen sequence. Every random choice in the scene is seeded, so ranges rendered on different
# machines cut together. Output: marketing/signal-lost/transfer/<shot>_<first>-<last>.mp4
# Rendering is resumable: run it again after an interruption and finished frames are kept.
set -euo pipefail
cd "$(dirname "$0")"                                   # marketing/signal-lost/blender
SHOT=$1; A=$2; B=$3
ROOT=$(cd .. && pwd)
log() { echo "[$(date +%T)] $*"; }

command -v ffmpeg >/dev/null || { log "installing ffmpeg"; apt-get update -qq && apt-get install -y -qq ffmpeg > /dev/null; }
if ! /opt/blender/bin/python -c "import bpy" 2>/dev/null; then
  log "installing Blender (bpy 5.3.0, Python 3.13)"
  python3.13 -m venv /opt/blender
  /opt/blender/bin/pip install -q bpy==5.3.0
fi
mkdir -p assets/tex assets/hdri
log "textures"; /opt/blender/bin/python assets/fetch_polyhaven.py > /dev/null
OWN=0; case $SHOT in s00|s00i|s09) OWN=1;; esac       # the station and the tunnel exit are scenes of their own
if [ $OWN = 0 ] && [ ! -s assets/person.blend ]; then log "building the passenger"; /opt/blender/bin/python build_body.py > /tmp/build_body.log 2>&1; fi
if [ $OWN = 0 ] && [ "$(ls ../screens/seq/main 2>/dev/null | wc -l)" -lt 672 ]; then
  log "shooting the laptop screen sequence (672 frames)"
  (cd ../screens && node seq.js shot main 4.0 672)
fi

log "rendering $SHOT $A-$B"
find "$ROOT/renders" -name '*.png' -size 0 -delete 2>/dev/null || true
if [ "$SHOT" = s00 ]; then                              # the station: its own scene, no passenger or laptop
  /opt/blender/bin/python prod/station.py range=$A-$B > /tmp/render_$SHOT.log 2>&1
elif [ "$SHOT" = s00i ]; then                           # the pre-roll: the ident on the station's billboard
  /opt/blender/bin/python prod/station.py pre=1 range=$A-$B > /tmp/render_$SHOT.log 2>&1
elif [ "$SHOT" = s09 ]; then                            # the tunnel exit outdoors: its own scene too
  /opt/blender/bin/python prod/portal.py range=$A-$B > /tmp/render_$SHOT.log 2>&1
else
  /opt/blender/bin/python prod/shots.py shot=$SHOT range=$A-$B > /tmp/render_$SHOT.log 2>&1
fi
n=$(seq $A $B | while read f; do [ -s "$ROOT/renders/$SHOT/$(printf %04d $f).png" ] && echo || true; done | wc -l)
if [ "$n" -ne $((B - A + 1)) ]; then log "only $n of $((B - A + 1)) frames rendered; see /tmp/render_$SHOT.log"; exit 1; fi

mkdir -p "$ROOT/transfer"
OUT="$ROOT/transfer/${SHOT}_${A}-${B}.mp4"
log "encoding $OUT"
ffmpeg -loglevel error -y -framerate 24 -start_number $A -i "$ROOT/renders/$SHOT/%04d.png" -frames:v $((B - A + 1)) \
  -c:v libx264 -preset slow -crf 10 -pix_fmt yuv444p10le "$OUT"
log "done: $OUT ($(du -h "$OUT" | cut -f1))"
