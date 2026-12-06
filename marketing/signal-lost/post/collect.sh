#!/bin/bash
# Collect the parallel renders: fetch every claude/signal-lost-render-* branch, take its transfer video(s)
# (marketing/signal-lost/transfer/<shot>_<first>-<last>.mp4, from blender/remote_render.sh) and unpack them
# into renders/<shot>/####.png with the shot's own frame numbers, as 16-bit PNGs for post/assemble.py.
#
#   marketing/signal-lost/post/collect.sh            # all branches
#   marketing/signal-lost/post/collect.sh s05        # only the transfers of shots matching s05
#
# Frames rendered on this machine are never overwritten. Prints what each shot now has.
set -euo pipefail
cd "$(dirname "$0")/.."                                      # marketing/signal-lost
ONLY=${1:-}
mkdir -p transfer
for br in $(git ls-remote --heads origin 'claude/signal-lost-render-*' | awk '{print $2}' | sed 's#^refs/heads/##'); do
  git fetch -q origin "$br"
  for p in $(git ls-tree -r --name-only FETCH_HEAD -- transfer/ | grep '\.mp4$' || true); do
    f=transfer/$(basename "$p")
    [ -s "$f" ] || git show "FETCH_HEAD:marketing/signal-lost/$p" > "$f" 2>/dev/null || git show "FETCH_HEAD:$p" > "$f"
  done
done
for f in transfer/*.mp4; do
  [ -e "$f" ] || continue
  b=$(basename "$f" .mp4); shot=${b%%_*}; range=${b#*_}; a=${range%-*}; z=${range#*-}
  [ -n "$ONLY" ] && [[ "$shot" != *"$ONLY"* ]] && continue
  n=$((z - a + 1)); d=renders/$shot; mkdir -p "$d"
  have=$(for i in $(seq "$a" "$z"); do [ -s "$d/$(printf %04d "$i").png" ] && echo || true; done | wc -l)
  if [ "$have" -eq "$n" ]; then echo "$b: all $n frames already here"; continue; fi
  tmp=$(mktemp -d)
  ffmpeg -v error -i "$f" -start_number "$a" -pix_fmt rgb48be "$tmp/%04d.png"
  got=$(ls "$tmp" | wc -l)
  [ "$got" -eq "$n" ] || { echo "$b: expected $n frames, decoded $got"; rm -rf "$tmp"; exit 1; }
  for p in "$tmp"/*.png; do [ -s "$d/$(basename "$p")" ] || mv "$p" "$d/"; done
  rm -rf "$tmp"
  echo "$b: unpacked $n frames into $d"
done
for s in s00 s01 s02 s02b s03 s04 s05 s06 s07 s08 s09; do
  printf "%s %s\n" "$s" "$(find renders/$s -name '*.png' -size +0 2>/dev/null | wc -l)"
done
