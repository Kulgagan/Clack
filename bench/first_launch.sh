#!/bin/bash
# The first launch from nothing, the second one, and an update over it, with the real release build and an empty home folder.
#
# Only the models are not fetched again: the empty home gets links to the ones on this Mac. The engine (Python and its libraries, about 0.5 GB) is
# downloaded for real. Nothing of a Clack that is installed here is read or changed, and no window opens.
#
# An old version is driven by its own start-up code, as in reality: give the folder with its sources (git archive <commit> | tar -x), with the
# release built in it.
#
# The folder has to be short (55 characters) for a version from before 2026-12-23: see short_speech_data in tts/kokoro.py.
#
# Usage: bench/first_launch.sh <folder for everything> [runs] [folder of an old version to update from]
# Calls: scripts/install.sh, swiftc, codesign. Needs: dist/Clack.zip (scripts/build-release.sh), the models.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
T="$1"; RUNS="${2:-5}"; OLD="${3:-}"; mkdir -p "$T"
build() {  # build <folder with the sources> <name>: that version's start-up code without its windows
  mkdir -p "$T/$2" && swiftc -O -parse-as-library -emit-module -emit-library -static -module-name ClackCore -o "$T/$2/libClackCore.a" -emit-module-path "$T/$2/ClackCore.swiftmodule" "$1"/shell/Clack/Core/*.swift &&
  swiftc -O -I "$T/$2" -L "$T/$2" -lClackCore -o "$T/$2/start" bench/first_launch/main.swift "$1/shell/Clack/Bridge/BrainProcess.swift" "$1/shell/Clack/Bridge/BrainClient.swift"
}
build "$PWD" new || exit 1
[[ -z "$OLD" ]] || build "$OLD" old || exit 1

put() {  # put <new|old> <zip>: install it as a user does, then let the start-up code run without the app's windows
  CLACK_ZIP_URL="file://$2" CLACK_INSTALL_DIR="$H/Applications" CLACK_NO_OPEN=1 bash scripts/install.sh > "$T/install.txt" 2>&1 || { tail -2 "$T/install.txt"; return 1; }
  cp "$T/$1/start" "$H/Applications/Clack.app/Contents/MacOS/Clack" && codesign --force --sign - "$H/Applications/Clack.app" 2>/dev/null
}
go() { HOME="$H" CFFIXED_USER_HOME="$H" "$H/Applications/Clack.app/Contents/MacOS/Clack" "$@" 2>>"$T/stderr.txt"; }

for n in $(seq "$RUNS"); do
  H="$T/h$n"; rm -rf "$H"; mkdir -p "$H/.cache"
  ln -s "$HOME/models" "$H/models"; ln -s "$HOME/.cache/huggingface" "$H/.cache/huggingface"
  echo "== run $n: ${OLD:+the old version }from nothing"; if [[ -n "$OLD" ]]; then put old "$OLD/dist/Clack.zip"; else put new "$PWD/dist/Clack.zip"; fi && go set 1.25 || echo "FAILED"
  if [[ -n "$OLD" ]]; then echo "== run $n: updated"; put new "$PWD/dist/Clack.zip" && go expect 1.25 || echo "FAILED"; fi
  echo "== run $n: again"; go expect 1.25 || echo "FAILED"
  du -sh "$H/Library" | cut -f1; rm -rf "$H"
done
