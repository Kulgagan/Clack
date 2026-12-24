#!/bin/bash
# Test scripts/install.sh: clean installs, updates, and everything that goes wrong on the way, each caused on purpose.
#
# It installs a tiny signed stand-in for Clack.app (or the zip in $1) from a local web server that can be slow, stop halfway or lie.
# Everything happens in a temporary folder. Nothing of a real Clack is read, stopped or changed.
#
# Usage: scripts/test-install.sh [dist/Clack.zip]
# Calls: install.sh, codesign, ditto, python3 (the server).
# Needs: macOS. Used by: .github/workflows/checks.yml.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
T="$(mktemp -d)"; OUT="$T/out"; SERVER=""
trap '[[ -n "$SERVER" ]] && kill "$SERVER" 2>/dev/null && wait "$SERVER" 2>/dev/null; chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT

ok() { printf 'ok    %s\n' "$*"; }
bad() { printf 'WRONG %s\n' "$*"; tail -5 "$OUT" | sed 's/^/        /'; touch "$T/failed"; }
version() { plutil -extract CFBundleShortVersionString raw "$1/Clack.app/Contents/Info.plist" 2>/dev/null || echo none; }
whole() { codesign --verify --deep --strict "$1/Clack.app" 2>/dev/null; }
clean() { [[ -z "$(ls -A "$1" | grep -v '^Clack.app$' || true)" ]]; }  # nothing half-done left lying around

make_app() {  # make_app <version> <zip>
  local a="$T/make/Clack.app"; rm -rf "$T/make"; mkdir -p "$a/Contents/MacOS" "$a/Contents/Resources"
  printf '#!/bin/sh\nexit 0\n' > "$a/Contents/MacOS/Clack"; chmod +x "$a/Contents/MacOS/Clack"
  head -c 3000000 /dev/urandom > "$a/Contents/Resources/data"
  plutil -create xml1 "$a/Contents/Info.plist"
  plutil -insert CFBundleExecutable -string Clack "$a/Contents/Info.plist"
  plutil -insert CFBundleIdentifier -string test.clack.install "$a/Contents/Info.plist"
  plutil -insert CFBundleShortVersionString -string "$1" "$a/Contents/Info.plist"
  codesign --force -s - "$a" 2>/dev/null
  ditto -c -k --keepParent "$a" "$2"
}

run() { CLACK_ZIP_URL="$1" CLACK_INSTALL_DIR="$2" CLACK_NO_OPEN=1 CLACK_STALL_S=2 bash scripts/install.sh > "$OUT" 2>&1; }

make_app 1.0.0 "$T/old.zip"; make_app 2.0.0 "$T/new.zip"
if [[ -n "${1:-}" ]]; then cp "$1" "$T/new.zip"; fi
mkdir "$T/x" && ditto -x -k "$T/new.zip" "$T/x" && NEW="$(version "$T/x")"
printf 'changed after signing' >> "$T/x/Clack.app/Contents/Resources/data"; mkdir -p "$T/x/Clack.app/Contents/Resources"; echo x > "$T/x/Clack.app/Contents/Resources/extra"
ditto -c -k --keepParent "$T/x/Clack.app" "$T/tampered.zip"

cat > "$T/server.py" <<'PY'
"""/ok /slow /cut (stops halfway, and goes on when asked for the rest) /cutalways /stall /error /once500"""
import http.server, os, sys, time
data = open(sys.argv[1], "rb").read(); seen = {}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.strip("/"); n = seen[p] = seen.get(p, 0) + 1
        if p == "error" or p == "once500" and n == 1: return self.send_error(500)
        start = int(self.headers.get("Range", "bytes=0-").split("=")[1].split("-")[0]); body = data[start:]
        self.send_response(206 if start else 200)
        if start: self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        try:
            if p == "slow":
                for i in range(0, len(body), len(data) // 8 + 1): self.wfile.write(body[i:i + len(data) // 8 + 1]); self.wfile.flush(); time.sleep(0.3)
            elif p == "cut" and n == 1 or p == "cutalways": self.wfile.write(body[: len(body) // 2]); self.wfile.flush(); self.connection.close()
            elif p == "stall": self.wfile.write(body[:1000]); self.wfile.flush(); time.sleep(60)
            else: self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError): pass
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); s.daemon_threads = True; print(s.server_port, flush=True); s.serve_forever()
PY
python3 "$T/server.py" "$T/new.zip" > "$T/port" & SERVER=$!
for _ in $(seq 50); do [[ -s "$T/port" ]] && break; sleep 0.1; done
URL="http://127.0.0.1:$(cat "$T/port")"

for n in 1 2 3 4 5; do
  d="$T/clean $n"; mkdir "$d"
  if run "file://$T/new.zip" "$d" && [[ "$(version "$d")" == "$NEW" ]] && whole "$d" && clean "$d"; then ok "clean install $n"; else bad "clean install $n"; fi
  d="$T/update $n"; mkdir "$d"; run "file://$T/old.zip" "$d"
  if [[ "$(version "$d")" == 1.0.0 ]] && run "$URL/ok" "$d" && [[ "$(version "$d")" == "$NEW" ]] && whole "$d" && clean "$d"; then ok "update $n"; else bad "update $n"; fi
done
for how in slow cut once500; do
  d="$T/$how"; mkdir "$d"
  if run "$URL/$how" "$d" && [[ "$(version "$d")" == "$NEW" ]] && whole "$d" && clean "$d"; then ok "a download that is $how"; else bad "a download that is $how"; fi
done

# What cannot work has to say so, and leave the app that was there as it was.
refused() {  # refused <what> <url> <words it must say>
  local d="$T/refused $1" OUT="$T/$1.out"; mkdir "$d"; run "file://$T/old.zip" "$d"
  if run "$2" "$d"; then bad "$1: it did not notice"; return; fi
  if grep -q "$3" "$OUT" && [[ "$(version "$d")" == 1.0.0 ]] && whole "$d" && clean "$d"; then ok "$1: says so, the old app is untouched"; else bad "$1"; fi
}
refused "app changed after signing" "file://$T/tampered.zip" "signature check" & W1=$!
head -c 200000 "$T/new.zip" > "$T/half.zip"
refused "damaged file" "file://$T/half.zip" "damaged" & W2=$!
refused "no such release" "$URL/error" "could not download" & W3=$!
refused "stalled connection" "$URL/stall" "could not download" & W4=$!
refused "connection that always breaks" "$URL/cutalways" "could not download\|damaged" & W5=$!
wait $W1 $W2 $W3 $W4 $W5

d="$T/read only"; mkdir "$d"; run "file://$T/old.zip" "$d"; chmod u-w "$d"
if ! run "file://$T/new.zip" "$d" && grep -q "can't write" "$T/out" && [[ "$(version "$d")" == 1.0.0 ]]; then ok "a folder it may not write to: says so"; else bad "a folder it may not write to"; fi
chmod u+w "$d"

# Stopped between moving the old app aside and moving the new one in: the old one goes back. This mv stops the installer after its
# first call (nth=1), or fails at the second (nth=2).
mkdir "$T/bin"
cat > "$T/bin/mv" <<'SH'
#!/bin/bash
n=$(( $(cat "$COUNT" 2>/dev/null || echo 0) + 1 )); echo $n > "$COUNT"
if [[ $HOW == fails && $n == 2 ]]; then exit 1; fi
/bin/mv "$@"; r=$?
if [[ $HOW == stopped && $n == 1 ]]; then kill -TERM $PPID; fi
exit $r
SH
chmod +x "$T/bin/mv"
for how in stopped fails; do
  d="$T/exchange $how"; mkdir "$d"; run "file://$T/old.zip" "$d"
  if ! PATH="$T/bin:$PATH" HOW=$how COUNT="$T/count $how" run "file://$T/new.zip" "$d" && [[ "$(version "$d")" == 1.0.0 ]] && whole "$d" && clean "$d"; then
    ok "the exchange of the two apps $how: the old one is back"; else bad "the exchange of the two apps $how"; fi
done
[[ ! -e "$T/failed" ]] && echo "all good" || { echo "something is wrong"; exit 1; }
