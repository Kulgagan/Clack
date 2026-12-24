#!/bin/zsh
# Build Clack.app with SwiftPM and sign it with the "Clack Dev" identity.
# Usage: scripts/build_app.sh [debug|release]   (default release)
#     CLACK_APP_OUT=/some/folder/Clack.app builds somewhere else (bench/real_eval.py tests a copy). The permissions go with
#     the signature, not the place, so a copy has them too.
# Calls: swift build (Package.swift), sed (fills __BRAIN_PROJECT__ / __BUILD_NUMBER__ in Info.plist),
#     security + codesign (signing with the entitlements).
# Needs: the Xcode Command Line Tools; optionally the "Clack Dev" identity from make_dev_cert.sh.
# Output: build/Clack.app with Resources/web copied in (dev build; the released app comes from
#     scripts/build-release.sh, keep the two in step); BrainProcess.swift finds the brain
#     through the ClackBrainProject Info.plist key.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG=${1:-release}
ROOT=$(cd .. && pwd)
APP=${CLACK_APP_OUT:-"$ROOT/build/Clack.app"}
swift build -c "$CONFIG" --product Clack
BIN=$(swift build -c "$CONFIG" --show-bin-path)/Clack
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Clack"
cp -R Clack/Resources/web "$APP/Contents/Resources/web"
sed -e "s|__BRAIN_PROJECT__|$ROOT/brain|" -e "s|__BUILD_NUMBER__|$(date +%Y%m%d%H%M)|" Clack/Info.plist > "$APP/Contents/Info.plist"
IDENTITY="Clack Dev"
# As text, not "| grep -q": under pipefail that fails now and then, and the app was signed ad-hoc (macOS then forgets its permissions).
if [[ "$(security find-identity -p codesigning)" == *"\"$IDENTITY\""* ]]; then
  codesign --force --sign "$IDENTITY" --entitlements Clack/Clack.entitlements --timestamp=none "$APP"
  echo "Signed with \"$IDENTITY\"."
else
  echo "warning: \"$IDENTITY\" not found (run scripts/make_dev_cert.sh); signing ad-hoc. Permissions will reset on every rebuild." >&2
  codesign --force --sign - --entitlements Clack/Clack.entitlements "$APP"
fi
codesign --verify --verbose=1 "$APP" 2>&1 | tail -1 || true
echo "Built $APP"
