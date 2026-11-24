#!/bin/zsh
# Build Sidekick.app with SwiftPM and sign it with the "Sidekick Dev" identity.
# Usage: scripts/build_app.sh [debug|release]   (default release)
# Calls: swift build (Package.swift), sed (fills __BRAIN_PROJECT__ / __BUILD_NUMBER__ in Info.plist),
#     security + codesign (signing with the entitlements).
# Needs: the Xcode Command Line Tools; optionally the "Sidekick Dev" identity from make_dev_cert.sh.
# Output: build/Sidekick.app with Resources/web copied in; BrainProcess.swift finds the brain
#     through the SidekickBrainProject Info.plist key.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG=${1:-release}
ROOT=$(cd .. && pwd)
APP="$ROOT/build/Sidekick.app"
swift build -c "$CONFIG" --product Sidekick
BIN=$(swift build -c "$CONFIG" --show-bin-path)/Sidekick
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Sidekick"
cp -R Sidekick/Resources/web "$APP/Contents/Resources/web"
sed -e "s|__BRAIN_PROJECT__|$ROOT/brain|" -e "s|__BUILD_NUMBER__|$(date +%Y%m%d%H%M)|" Sidekick/Info.plist > "$APP/Contents/Info.plist"
IDENTITY="Sidekick Dev"
if security find-identity -p codesigning | grep -q "\"$IDENTITY\""; then
  codesign --force --sign "$IDENTITY" --entitlements Sidekick/Sidekick.entitlements --timestamp=none "$APP"
  echo "Signed with \"$IDENTITY\"."
else
  echo "warning: \"$IDENTITY\" not found (run scripts/make_dev_cert.sh); signing ad-hoc. Permissions will reset on every rebuild." >&2
  codesign --force --sign - --entitlements Sidekick/Sidekick.entitlements "$APP"
fi
codesign --verify --verbose=1 "$APP" 2>&1 | tail -1 || true
echo "Built $APP"
