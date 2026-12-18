#!/usr/bin/env bash
# render.sh: the teaser, start to finish.
#   1. sound: cue sheet from the timeline, then every effect synthesised and mastered (audio/)
#   2. picture at 240 fps (Remotion), then every 4 frames averaged into one 60 fps frame: true motion
#      blur with a 360-degree shutter, so fast moves smear like a camera's instead of strobing
#   3. a whisper of grain (stops the soft gradients banding in 8-bit H.264), BT.709 tags, the sound
# Needs: node + this folder's npm install, ffmpeg, python3 with numpy scipy soundfile pyloudnorm.
# Env: PY (python), CONC (render concurrency).
set -euo pipefail
cd "$(dirname "$0")"
PY=${PY:-python3}
CONC=${CONC:-4}
mkdir -p out

npx tsx scripts/cues.ts > audio/cues.json
"$PY" audio/sfx.py

if [ ! -f out/master240.mp4 ] || [ "${RERENDER:-1}" = 1 ]; then
  npx remotion render Teaser240 out/master240.tmp.mp4 --codec=h264 --crf=12 --pixel-format=yuv444p \
    --concurrency="$CONC" --log=error
  mv out/master240.tmp.mp4 out/master240.mp4
fi

ffmpeg -v error -y -i out/master240.mp4 -i audio/teaser-sfx.wav \
  -filter_complex "[0:v]tmix=frames=4:weights='1 1 1 1',select='eq(mod(n\,4)\,3)',setpts=N/(60*TB),fps=60,noise=alls=2:allf=t,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]" \
  -map "[v]" -map 1:a -c:v libx264 -preset slow -crf 15 -profile:v high -tune film \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -c:a aac -b:a 320k -ar 48000 -movflags +faststart -shortest out/clack-teaser.tmp.mp4
mv out/clack-teaser.tmp.mp4 out/clack-teaser.mp4
echo "wrote out/clack-teaser.mp4"
