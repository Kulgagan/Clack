#!/bin/bash
# Install or update Clack from the latest GitHub release, without macOS's "Apple could not verify
# Clack is free of malware" block.
#
# Usage, in Terminal:
#   curl -fsSL https://raw.githubusercontent.com/Kulgagan/Clack/main/scripts/install.sh | bash
#
# Why this exists: Clack is ad-hoc signed (no paid Apple Developer ID, so no notarization). A web
# browser marks everything it downloads with the com.apple.quarantine flag, and Gatekeeper refuses
# to open a quarantined app that Apple hasn't notarized until the user clicks "Open Anyway" in
# System Settings. curl doesn't set that flag, so the app this script installs opens straight away.
# It is the same Clack.app that is in the release's Clack.dmg, checked with codesign --verify.
#
# Env (all optional):
#   CLACK_DMG_URL      the disk image to install (default: the latest release's Clack.dmg; a
#                      file:// URL installs a local build or a Clack.dmg you already downloaded)
#   CLACK_INSTALL_DIR  the folder Clack.app goes in (default: /Applications, or ~/Applications
#                      when /Applications isn't writable)
#   CLACK_NO_OPEN=1    don't open Clack at the end
# Calls: curl, hdiutil (attach/detach), codesign (--verify), ditto, xattr, pgrep/ps/kill, open.
# Needs: an Apple Silicon Mac on macOS 14.2 or later. No sudo.
# Keep in step with: scripts/build-dmg.sh (Clack.app sits at the root of Clack.dmg) and
#     .github/workflows/release.yml (the release asset is always named Clack.dmg).
#
# Everything runs inside main(), called on the last line, so a download of this script that
# stops halfway does nothing.
set -euo pipefail

APP_NAME="Clack"
DMG_URL="${CLACK_DMG_URL:-https://github.com/Kulgagan/Clack/releases/latest/download/Clack.dmg}"
MIN_MACOS="14.2"

TMP=""
MOUNT=""
STAGED=""

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

cleanup() {
  if [[ -n "$MOUNT" ]]; then hdiutil detach -quiet "$MOUNT" 2>/dev/null || hdiutil detach -quiet -force "$MOUNT" 2>/dev/null || true; fi
  if [[ -n "$STAGED" ]]; then rm -rf "$STAGED"; fi
  if [[ -n "$TMP" ]] && ! mount | grep -q " on $TMP/"; then rm -rf "$TMP"; fi
}

# True when dotted version $1 >= $2 (numbers only, up to three parts).
version_at_least() {
  local IFS=.
  local -a a=($1) b=($2)
  local i
  for i in 0 1 2; do
    (( ${a[i]:-0} > ${b[i]:-0} )) && return 0
    (( ${a[i]:-0} < ${b[i]:-0} )) && return 1
  done
  return 0
}

# Quit a Clack that is running from the copy about to be replaced. The brain exits by itself when
# the app goes (it watches a pipe from the app), so a plain SIGTERM is enough.
quit_running() {
  local app="$1" pid exe pids=""
  for pid in $(pgrep -x "$APP_NAME" 2>/dev/null || true); do
    exe="$(ps -o comm= -p "$pid" 2>/dev/null || true)"
    if [[ "$exe" == "$app/"* ]]; then pids="$pids $pid"; fi
  done
  [[ -n "$pids" ]] || return 0
  say "Quitting the running $APP_NAME"
  kill -TERM $pids 2>/dev/null || true
  local tries=0
  while (( tries < 20 )); do
    local alive=0
    for pid in $pids; do kill -0 "$pid" 2>/dev/null && alive=1; done
    (( alive == 0 )) && return 0
    sleep 0.5
    tries=$((tries + 1))
  done
  kill -KILL $pids 2>/dev/null || true
}

main() {
  trap cleanup EXIT

  [[ "$(uname -s)" == "Darwin" ]] || die "$APP_NAME is a Mac app; this installer only runs on macOS."
  # hw.optional.arm64 is 1 on Apple Silicon even when this shell runs under Rosetta.
  [[ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" == "1" ]] \
    || die "$APP_NAME needs an Apple Silicon Mac (M1 or later). Its models run on MLX, which Intel Macs can't run."
  local macos
  macos="$(sw_vers -productVersion)"
  version_at_least "$macos" "$MIN_MACOS" || die "$APP_NAME needs macOS $MIN_MACOS or later (this Mac has $macos)."

  local dest="${CLACK_INSTALL_DIR:-}"
  if [[ -z "$dest" ]]; then
    if [[ -w /Applications ]]; then dest="/Applications"; else dest="$HOME/Applications"; fi
  fi
  mkdir -p "$dest" || die "could not create $dest"
  [[ -w "$dest" ]] || die "can't write to $dest. Set CLACK_INSTALL_DIR to a folder you own."
  dest="$(cd "$dest" && pwd -P)"
  local app="$dest/$APP_NAME.app"

  TMP="$(cd "$(mktemp -d)" && pwd -P)"
  say "Downloading $APP_NAME"
  curl -fL --retry 3 --progress-bar -o "$TMP/$APP_NAME.dmg" "$DMG_URL" \
    || die "could not download $DMG_URL. Check your connection and try again."

  say "Checking the download"
  MOUNT="$TMP/mnt"
  mkdir "$MOUNT"
  # attach checks the image's checksums, so a damaged download fails here.
  hdiutil attach "$TMP/$APP_NAME.dmg" -nobrowse -readonly -noautoopen -mountpoint "$MOUNT" -quiet \
    || die "the downloaded disk image is damaged. Run the installer again."
  local src="$MOUNT/$APP_NAME.app"
  [[ -d "$src" ]] || die "$APP_NAME.app is missing from the disk image."
  codesign --verify --deep --strict "$src" 2>/dev/null || die "the app in the download fails its signature check."
  local version
  version="$(plutil -extract CFBundleShortVersionString raw "$src/Contents/Info.plist" 2>/dev/null || echo "?")"

  say "Installing $APP_NAME $version in $dest"
  # Copy next to the destination first, so a failed copy never leaves a half-installed app.
  STAGED="$dest/.$APP_NAME.app.installing"
  rm -rf "$STAGED"
  ditto "$src" "$STAGED" || die "could not copy $APP_NAME.app into $dest (is the disk full?)."
  # Nothing here should carry the quarantine flag (curl doesn't set it), but a file:// URL may
  # point at a disk image a browser downloaded. Clearing it is what lets the app open without
  # the Gatekeeper block.
  xattr -dr com.apple.quarantine "$STAGED" 2>/dev/null || true
  codesign --verify --deep --strict "$STAGED" 2>/dev/null || die "the copied app fails its signature check."
  quit_running "$app"
  if [[ -e "$app" ]]; then
    rm -rf "$app" || die "could not remove the old $app. Quit $APP_NAME and run the installer again."
  fi
  mv "$STAGED" "$app"
  STAGED=""

  hdiutil detach -quiet "$MOUNT" 2>/dev/null || true
  MOUNT=""

  if [[ "${CLACK_NO_OPEN:-}" != "1" ]]; then
    say "Opening $APP_NAME"
    open "$app" || die "installed $app, but it didn't open. Try opening it from Finder."
  fi

  printf '\n\033[1m%s %s is installed in %s.\033[0m\n' "$APP_NAME" "$version" "$dest"
  printf '%s\n' \
    "It lives in the menu bar. Grant the permissions its welcome window asks for." \
    "The first launch downloads the engine and models (about 11 GB) once, with progress." \
    "To update later, run this same command again."
}

main "$@"
