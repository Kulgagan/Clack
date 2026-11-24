#!/bin/zsh
# Create a local self-signed code-signing identity "Sidekick Dev" in the login
# keychain. macOS ties Screen Recording / Accessibility / Microphone / Input
# Monitoring grants to the code signature; a stable identity keeps them across
# rebuilds (ad-hoc signing loses them every time). Safe to re-run: it does
# nothing if the identity already exists.
# Calls: /usr/bin/openssl (key + self-signed cert + PKCS#12), security import (login keychain).
# Needs: macOS with the login keychain unlocked.
# Used by: developers once before build_app.sh.
set -euo pipefail
NAME="Sidekick Dev"
KEYCHAIN="$HOME/Library/Keychains/login.keychain-db"
if security find-identity -p codesigning "$KEYCHAIN" | grep -q "\"$NAME\""; then
  echo "Identity \"$NAME\" already exists."
  exit 0
fi
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/cert.cnf" <<CNF
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = $NAME
[ext]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
CNF
/usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -keyout "$TMP/key.pem" -out "$TMP/cert.pem" -config "$TMP/cert.cnf" >/dev/null 2>&1
PASS=$(/usr/bin/openssl rand -hex 16)
/usr/bin/openssl pkcs12 -export -inkey "$TMP/key.pem" -in "$TMP/cert.pem" -name "$NAME" -out "$TMP/id.p12" -passout "pass:$PASS" >/dev/null 2>&1
security import "$TMP/id.p12" -k "$KEYCHAIN" -P "$PASS" -T /usr/bin/codesign -T /usr/bin/security >/dev/null
echo "Imported \"$NAME\" into the login keychain."
echo "Note: the certificate is self-signed and untrusted; codesign can still use it."
