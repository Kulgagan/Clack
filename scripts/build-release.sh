#!/bin/bash
# Build dist/Clack.zip: a Release, Apple Silicon (arm64), ad-hoc signed Clack.app with the Python
# brain and uv bundled. Users install it with scripts/install.sh (the README's one Terminal
# command) and install nothing else: on first launch the app downloads Python, the brain's
# libraries and the models itself, with progress. No Apple Developer account, Developer ID
# certificate or notarization is involved.
#
# Usage: scripts/build-release.sh
#   CLACK_VERSION=v0.2.0 scripts/build-release.sh   sets the app's version (the release workflow
#                                                    passes the tag); without it the Info.plist
#                                                    value is kept.
#   UV_BINARY=/path/to/uv scripts/build-release.sh   the uv to bundle (default: the uv on PATH;
#                                                    the release workflow installs a pinned one).
# Calls: swift build (shell/Package.swift), rsync + cp (brain, config, licenses into Resources; uv
#     into Contents/MacOS), plutil (Info.plist), codesign (ad-hoc), ditto (zips the app, then
#     unzips it again to check the result).
# Needs: a Mac with Xcode or the Command Line Tools, and uv 0.8 or later (arm64).
# Output: dist/Clack.zip, holding Clack.app at its root. The name has no version on purpose, so
#     releases/latest/download/Clack.zip (what install.sh downloads) always points at the newest
#     build. dist/stage/Clack.app is left for a look inside.
# Used by: .github/workflows/release.yml, or by hand before a release. Test the result with
#     CLACK_ZIP_URL=file://$PWD/dist/Clack.zip CLACK_INSTALL_DIR=/tmp/clack scripts/install.sh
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
ZIP="$DIST/$APP_NAME.zip"

STEP="starting"
TMP=""

step() { STEP="$1"; printf '\n==> %s\n' "$1"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
cleanup() {
  local rc=$?
  if [[ -n "$TMP" ]]; then rm -rf "$TMP"; fi
  if (( rc != 0 )); then printf '\nerror: build-release.sh failed while %s (exit %d)\n' "$STEP" "$rc" >&2; fi
}
trap cleanup EXIT
TMP="$(mktemp -d)"

step "checking tools"
[[ "$(uname -s)" == "Darwin" ]] || die "this script only runs on macOS"
for tool in swift codesign plutil rsync ditto lipo; do
  command -v "$tool" >/dev/null || die "'$tool' not found. Install the Xcode Command Line Tools: xcode-select --install"
done
swift --version 2>&1 | head -1

UV_SRC="${UV_BINARY:-$(command -v uv || true)}"
[[ -n "$UV_SRC" && -x "$UV_SRC" ]] || die "uv not found. Install it (brew install uv) or set UV_BINARY=/path/to/uv"
# Compared as text: "lipo | grep -q" fails now and then under pipefail, because grep stops reading early.
[[ " $(lipo -archs "$UV_SRC" 2>/dev/null) " == *" arm64 "* ]] || die "$UV_SRC is not an arm64 binary"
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
[[ " $(lipo -archs "$BIN") " == *" arm64 "* ]] || die "$BIN has no arm64 slice ($(lipo -archs "$BIN"))"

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

step "zipping $ZIP"
rm -f "$ZIP"
# ditto keeps the bundle's symlinks, permissions and code signature intact (plain zip may not).
# --norsrc --noextattr leave out extended attributes (only macOS's com.apple.provenance here):
# the signature doesn't use them, and as ._ files they would break it for other unzip tools.
ditto -c -k --norsrc --noextattr --keepParent "$APP" "$ZIP" || die "could not zip $APP_NAME.app"

step "checking the zip"
CHECK="$TMP/check"
mkdir "$CHECK"
ditto -x -k "$ZIP" "$CHECK" || die "could not unzip $ZIP"
[[ -d "$CHECK/$APP_NAME.app" ]] || die "$APP_NAME.app is missing from the zip"
codesign --verify --deep --strict "$CHECK/$APP_NAME.app" || die "the app in the zip fails its signature check"
[[ -f "$CHECK/$APP_NAME.app/Contents/Resources/brain/pyproject.toml" ]] || die "the brain is missing from the app in the zip"
"$CHECK/$APP_NAME.app/Contents/MacOS/uv" --version >/dev/null || die "the bundled uv does not run from the zip"

STEP="done"
printf '\nBuilt %s (%s)\nsha256 %s\n' "$ZIP" "$(du -h "$ZIP" | cut -f1 | tr -d ' ')" "$(shasum -a 256 "$ZIP" | cut -d' ' -f1)"
