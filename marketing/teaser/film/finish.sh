#!/bin/bash
# Frames + sound -> the finished film.   ./finish.sh frames/ out.mp4 [fps] [step]
# A whisper of moving grain keeps the soft gradients from banding once Instagram has compressed them.
set -e; cd "$(dirname "$0")"; IN=${1:-frames}; OUT=${2:-../clack-teaser-reels.mp4}; FPS=${3:-60}; PY=${PY:-python3}; WAV=${WAV:-clack-launch-sfx.wav}
[ -f "$WAV" ] || $PY sound.py "$WAV"
n=$(ls "$IN" | grep -c '^[0-9]\{4\}\.png$'); [ "$n" -ge $((18 * FPS)) ] || { echo "only $n of $((18 * FPS)) frames"; exit 1; }
ffmpeg -y -v error -stats -framerate "$FPS" -i "$IN/%04d.png" -i "$WAV" \
  -vf "format=gbrp16le,scale=1080:1920:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv444p10le,noise=c0s=5:c0f=t+u,format=yuv420p" \
  -c:v libx264 -preset slow -crf 14 -maxrate 24M -bufsize 48M -profile:v high -g "$FPS" -bf 2 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -c:a aac -b:a 320k -ar 48000 -t 18 -movflags +faststart "$OUT"
