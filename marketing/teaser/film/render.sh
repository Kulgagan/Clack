#!/bin/bash
# Renders the film at 60 fps in parallel workers that skip finished frames, so it can be stopped and
# started again. Even frames come first: halfway through there is a full 30 fps version.
#   PY=/path/to/python-with-bpy ./render.sh frames/                    9:16, 1080 x 1920
#   FORMAT=wide PY=... ./render.sh frames-wide/                        16:9, 1920 x 1080
# then ./finish.sh. HALVES="0" renders only the even frames.
cd "$(dirname "$0")"; OUT=${1:-frames}; PY=${PY:-python3}; J=${J:-3}; FPS=60; END=1080; mkdir -p "$OUT"
export FORMAT=${FORMAT:-tall}; [ "$FORMAT" = wide ] && PX=1920 || PX=1080
for half in ${HALVES:-0 1}; do
  for k in $(seq 0 $((J - 1))); do
    ( for try in 1 2 3; do $PY film.py --range $((half + 2 * k)) $END --step $((2 * J)) --fps $FPS --w ${W:-$PX} --spp ${SPP:-5} --out "$OUT" >> "$OUT/worker$k.log" 2>&1 && break; done ) &
  done; wait
done
