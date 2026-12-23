#!/bin/bash
# The first launch from nothing, the second one, and an update over it, with the real release build and an empty home folder.
#
# Only the models are not fetched again: the empty home gets links to the ones on this Mac. The engine (Python and its libraries, about 0.5 GB) is
# downloaded for real. Nothing of a Clack that is installed here is read or changed, and no window opens.
#
# Usage: bench/first_launch.sh <folder for everything> [runs] [old Clack.zip to update from]
# Calls: scripts/install.sh, swiftc, codesign. Needs: dist/Clack.zip (scripts/build-release.sh), the models.
set -uo pipefail
cd "$(dirname "$0")/.."
T="$1"; RUNS="${2:-5}"; OLD="${3:-}"; mkdir -p "$T"
swiftc -O -parse-as-library -emit-module -emit-library -static -module-name ClackCore -o "$T/libClackCore.a" -emit-module-path "$T/ClackCore.swiftmodule" shell/Clack/Core/*.swift || exit 1
swiftc -O -I "$T" -L "$T" -lClackCore -o "$T/start" bench/first_launch/main.swift shell/Clack/Bridge/BrainProcess.swift shell/Clack/Bridge/BrainClient.swift || exit 1

put() {  # put <zip>: install it as a user does, then let the start-up code run without the app's windows
  CLACK_ZIP_URL="file://$1" CLACK_INSTALL_DIR="$H/Applications" CLACK_NO_OPEN=1 bash scripts/install.sh > "$T/install.txt" 2>&1 || { tail -2 "$T/install.txt"; return 1; }
  cp "$T/start" "$H/Applications/Clack.app/Contents/MacOS/Clack" && codesign --force --sign - "$H/Applications/Clack.app" 2>/dev/null
}
go() { HOME="$H" CFFIXED_USER_HOME="$H" "$H/Applications/Clack.app/Contents/MacOS/Clack" "$@" 2>>"$T/stderr.txt"; }

for n in $(seq "$RUNS"); do
  H="$T/home $n"; rm -rf "$H"; mkdir -p "$H/.cache"
  ln -s "$HOME/models" "$H/models"; ln -s "$HOME/.cache/huggingface" "$H/.cache/huggingface"
  echo "== run $n: ${OLD:+the old version }from nothing"; put "${OLD:-$PWD/dist/Clack.zip}" && go set 1.25 || echo "FAILED"
  if [[ -n "$OLD" ]]; then echo "== run $n: updated"; put "$PWD/dist/Clack.zip" && go expect 1.25 || echo "FAILED"; fi
  echo "== run $n: again"; go expect 1.25 || echo "FAILED"
  du -sh "$H/Library" | cut -f1; rm -rf "$H"
done
