#!/bin/bash
# Render every production shot in order, full quality. Resumable: frames already on disk are skipped,
# so re-run after an interruption (delete any 0-byte placeholder PNG left by a killed frame first).
cd "$(dirname "$0")"
LOG=${LOG:-/tmp/signal-lost-logs}; mkdir -p "$LOG"
find ../renders -name '*.png' -size 0 -delete 2>/dev/null
for s in ${SHOTS:-s01 s02 s03 s04 s05 s06 s07 s08}; do
  echo "$(date +%T) start $s" >> "$LOG/queue.log"
  /opt/blender/bin/python prod/shots.py shot=$s > "$LOG/render_$s.log" 2>&1
  echo "$(date +%T) done $s ($(ls ../renders/$s | wc -l) frames)" >> "$LOG/queue.log"
done
