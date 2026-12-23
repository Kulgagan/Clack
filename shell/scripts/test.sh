#!/bin/zsh
# Run the Swift tests: shell/scripts/test.sh [swift test arguments]
#
# Plain `swift test` fails when only the Command Line Tools are installed: since version 26.5 their Testing.framework is not
# on the search path ("no such module 'Testing'"). Naming it in Package.swift is worse: SwiftPM's own test runner still does
# not find it, runs nothing and reports success. So the flags are given here, and a run without tests is a failure.
#
# Calls: swift test. Needs: Xcode or the Command Line Tools. Used by: .github/workflows/ci.yml, developers before a commit.
set -uo pipefail
cd "$(dirname "$0")/.."
FLAGS=()
TOOLS=/Library/Developer/CommandLineTools
F=$TOOLS/Library/Developer/Frameworks
if [[ "$(xcode-select -p)" == $TOOLS* && -d $F/Testing.framework ]]; then
  FLAGS=(-Xswiftc -F -Xswiftc $F -Xlinker -F -Xlinker $F -Xlinker -rpath -Xlinker $F -Xlinker -rpath -Xlinker $TOOLS/Library/Developer/usr/lib)
fi
OUT=$(mktemp -t clack-swift-test)
trap 'rm -f $OUT' EXIT
swift test "${FLAGS[@]}" "$@" 2>&1 | tee "$OUT"
STATUS=${pipestatus[1]}
if (( STATUS == 0 )) && ! grep -qE "Test run with [1-9][0-9]* tests" "$OUT"; then
  echo "error: swift test ran no tests" >&2
  exit 1
fi
if grep -q "warning:" "$OUT"; then
  echo "error: the build has warnings" >&2
  exit 1
fi
exit $STATUS
