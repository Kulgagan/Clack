#!/bin/bash
# Renders the film: 1080 x 1920, 60 fps, in parallel workers that skip finished frames, so it can be
# stopped and started again. Even frames come first: halfway through there is a full 30 fps version.
#   PY=/path/to/python-with-bpy ./render.sh frames/   then   ./finish.sh frames/ out.mp4
cd "$(dirname "$0")"; OUT=${1:-frames}; PY=${PY:-python3}; J=${J:-3}; FPS=60; END=1080; mkdir -p "$OUT"
for half in 0 1; do
  for k in $(seq 0 $((J - 1))); do
    ( for try in 1 2 3; do $PY film.py --range $((half + 2 * k)) $END --step $((2 * J)) --fps $FPS --w ${W:-1080} --spp ${SPP:-5} --out "$OUT" >> "$OUT/worker$k.log" 2>&1 && break; done ) &
  done; wait
done
