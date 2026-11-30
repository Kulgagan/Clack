#!/bin/bash
# Build dist/Clack.dmg: a Release, Apple Silicon (arm64), ad-hoc signed Clack.app with the Python
# brain and uv bundled, inside a drag-to-Applications disk image. Users install nothing else: on
# first launch the app downloads Python, the brain's libraries and the models itself, with progress.
# No Apple Developer account, Developer ID certificate or notarization is involved.
#
# Usage: scripts/build-dmg.sh
#   CLACK_VERSION=v0.2.0 scripts/build-dmg.sh   sets the app's version (the release workflow passes
#                                                the tag); without it the Info.plist value is kept.
#   UV_BINARY=/path/to/uv scripts/build-dmg.sh   the uv to bundle (default: the uv on PATH; the
#                                                release workflow installs a pinned one).
# Calls: swift build (shell/Package.swift), rsync + cp (brain, config, licenses into Resources; uv into
#     Contents/MacOS), plutil (Info.plist), codesign (ad-hoc), create-dmg if installed (Homebrew's
#     create-dmg), otherwise hdiutil; then hdiutil verify / attach to check the result.
# Needs: a Mac with Xcode or the Command Line Tools, and uv 0.8 or later (arm64).
# Output: dist/Clack.dmg. The name has no version on purpose, so the README's
#     releases/latest/download/Clack.dmg link always points at the newest build.
# Used by: .github/workflows/release.yml, or by hand before a release. scripts/install.sh installs
#     the result and expects Clack.app at the root of the image.
#
# Why arm64 only: the brain runs its models on MLX, which needs Apple Silicon, so an Intel slice
# would launch and then fail. Why the brain is bundled: the dev build (shell/scripts/build_app.sh)
# points Info.plist's ClackBrainProject at the repo; here that key is removed and BrainProcess.swift
# falls back to Contents/Resources/brain. Keep this script in step with build_app.sh when the app
# gains resources.
set -euo pipefail

APP_NAME="Clack"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SHELL_DIR="$ROOT/shell"
DIST="$ROOT/dist"
STAGE="$DIST/stage"
APP="$STAGE/$APP_NAME.app"
DMG="$DIST/$APP_NAME.dmg"

STEP="starting"
TMP=""
MOUNT=""

step() { STEP="$1"; printf '\n==> %s\n' "$1"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
cleanup() {
  local rc=$?
  if [[ -n "$MOUNT" ]]; then hdiutil detach -quiet "$MOUNT" 2>/dev/null || hdiutil detach -quiet -force "$MOUNT" 2>/dev/null || true; fi
  if [[ -n "$TMP" ]] && ! mount | grep -q " on $TMP/"; then rm -rf "$TMP"; fi
  if (( rc != 0 )); then printf '\nerror: build-dmg.sh failed while %s (exit %d)\n' "$STEP" "$rc" >&2; fi
}
trap cleanup EXIT
TMP="$(cd "$(mktemp -d)" && pwd -P)"   # resolved (/private/var/...) so the mount check below matches

step "checking tools"
[[ "$(uname -s)" == "Darwin" ]] || die "this script only runs on macOS"
for tool in swift codesign hdiutil plutil rsync ditto lipo; do
  command -v "$tool" >/dev/null || die "'$tool' not found. Install the Xcode Command Line Tools: xcode-select --install"
done
swift --version 2>&1 | head -1

UV_SRC="${UV_BINARY:-$(command -v uv || true)}"
[[ -n "$UV_SRC" && -x "$UV_SRC" ]] || die "uv not found. Install it (brew install uv) or set UV_BINARY=/path/to/uv"
lipo -archs "$UV_SRC" 2>/dev/null | grep -qw arm64 || die "$UV_SRC is not an arm64 binary"
UV_VERSION="$("$UV_SRC" --version | awk '{print $2}')"
IFS=. read -r uv_major uv_minor _ <<< "$UV_VERSION"
(( uv_major > 0 || uv_minor >= 8 )) || die "uv $UV_VERSION is too old to bundle (need 0.8 or later)"
echo "bundling uv $UV_VERSION from $UV_SRC"

VERSION=""
if [[ -n "${CLACK_VERSION:-}" ]]; then
  VERSION="${CLACK_VERSION#v}"   # v0.2.0 -> 0.2.0
  VERSION="${VERSION%%-*}"       # 1.0.0-beta.1 -> 1.0.0 (CFBundleShortVersionString is numbers only)
  [[ "$VERSION" =~ ^[0-9]+(\.[0-9]+){0,2}$ ]] || die "CLACK_VERSION '$CLACK_VERSION' is not like v1.2.3"
fi

step "building the Swift app (release, arm64)"
cd "$SHELL_DIR"
swift build -c release --arch arm64 --product "$APP_NAME" || die "swift build failed"
BIN="$(swift build -c release --arch arm64 --show-bin-path)/$APP_NAME"
[[ -x "$BIN" ]] || die "built binary not found at $BIN"
lipo -archs "$BIN" | grep -qw arm64 || die "$BIN has no arm64 slice ($(lipo -archs "$BIN"))"

step "assembling $APP_NAME.app"
rm -rf "$STAGE"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/$APP_NAME"
# BrainProcess.swift runs this uv (Bundle.main auxiliary executable) to set up and start the brain.
cp "$UV_SRC" "$APP/Contents/MacOS/uv"
chmod 755 "$APP/Contents/MacOS/uv"
cp -R "$SHELL_DIR/Clack/Resources/web" "$APP/Contents/Resources/web"

PLIST="$APP/Contents/Info.plist"
sed -e "s|__BRAIN_PROJECT__||" -e "s|__BUILD_NUMBER__|$(date +%Y%m%d%H%M)|" "$SHELL_DIR/Clack/Info.plist" > "$PLIST"
# Without ClackBrainProject the app uses the brain bundled in Contents/Resources/brain.
plutil -remove ClackBrainProject "$PLIST"
if [[ -n "$VERSION" ]]; then plutil -replace CFBundleShortVersionString -string "$VERSION" "$PLIST"; fi
plutil -lint "$PLIST" >/dev/null || die "Info.plist is invalid"
echo "version $(plutil -extract CFBundleShortVersionString raw "$PLIST") ($(plutil -extract CFBundleVersion raw "$PLIST"))"

step "bundling the brain, model config and licenses"
BRAIN="$APP/Contents/Resources/brain"
mkdir -p "$BRAIN" "$APP/Contents/Resources/config"
cp "$ROOT/brain/pyproject.toml" "$ROOT/brain/uv.lock" "$BRAIN/"
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' "$ROOT/brain/clack_brain" "$BRAIN/"
# llm/profiles.py reads <brain>/../config/models.toml.
cp "$ROOT/config/models.toml" "$APP/Contents/Resources/config/models.toml"
cp -R "$ROOT/LICENSES" "$APP/Contents/Resources/LICENSES"
[[ -f "$BRAIN/clack_brain/__main__.py" ]] || die "brain sources missing from the bundle"

step "ad-hoc signing"
xattr -cr "$APP"   # stray extended attributes make codesign refuse the bundle
codesign --force --sign - "$APP/Contents/MacOS/uv" || die "codesign failed for the bundled uv"   # inside out
codesign --force --deep --sign - --entitlements "$SHELL_DIR/Clack/Clack.entitlements" "$APP" \
  || die "codesign failed"
codesign --verify --deep --strict --verbose=2 "$APP" || die "signature check failed"

step "creating $DMG"
rm -f "$DMG"
made=0
if command -v create-dmg >/dev/null && create-dmg --help 2>&1 | grep -q -- '--app-drop-link'; then
  if create-dmg \
      --volname "$APP_NAME" \
      --window-size 560 360 \
      --icon-size 128 \
      --icon "$APP_NAME.app" 150 170 \
      --hide-extension "$APP_NAME.app" \
      --app-drop-link 410 170 \
      "$DMG" "$STAGE"; then
    made=1
  else
    echo "warning: create-dmg failed; falling back to hdiutil" >&2
    rm -f "$DMG"
  fi
fi
if (( made == 0 )); then
  mkdir "$TMP/root"
  ditto "$APP" "$TMP/root/$APP_NAME.app"
  ln -s /Applications "$TMP/root/Applications"
  # hdiutil create sometimes fails with "Resource busy" on CI machines; retry a few times.
  for attempt in 1 2 3; do
    if hdiutil create -volname "$APP_NAME" -srcfolder "$TMP/root" -fs HFS+ -format UDZO -ov "$DMG"; then
      made=1; break
    fi
    echo "warning: hdiutil create failed (attempt $attempt of 3)" >&2
    sleep 5
  done
  (( made == 1 )) || die "hdiutil could not create the disk image"
fi

step "verifying the disk image"
hdiutil verify "$DMG" || die "hdiutil verify failed"
MOUNT="$TMP/mnt"
hdiutil attach "$DMG" -nobrowse -readonly -noautoopen -mountpoint "$MOUNT" -quiet || die "could not mount $DMG"
[[ -d "$MOUNT/$APP_NAME.app" ]] || die "$APP_NAME.app is missing from the disk image"
[[ -L "$MOUNT/Applications" && "$(readlink "$MOUNT/Applications")" == "/Applications" ]] \
  || die "the Applications shortcut is missing from the disk image"
codesign --verify --deep --strict "$MOUNT/$APP_NAME.app" || die "the app in the disk image fails its signature check"
[[ -f "$MOUNT/$APP_NAME.app/Contents/Resources/brain/pyproject.toml" ]] || die "the brain is missing from the app in the disk image"
"$MOUNT/$APP_NAME.app/Contents/MacOS/uv" --version >/dev/null || die "the bundled uv does not run from the disk image"
hdiutil detach -quiet "$MOUNT"
MOUNT=""

STEP="done"
printf '\nBuilt %s (%s)\nsha256 %s\n' "$DMG" "$(du -h "$DMG" | cut -f1 | tr -d ' ')" "$(shasum -a 256 "$DMG" | cut -d' ' -f1)"
