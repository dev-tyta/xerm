#!/usr/bin/env bash
# Acceptance test: build the tarball, install it into a throwaway HOME, run the daemon against fixture
# transcripts, check the CLI, and enforce the idle-memory budget. Exit 0 only if everything passes.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
fail() { echo "FAIL: $*" >&2; exit 1; }

VERSION=test scripts/package.sh >/dev/null
tarball=$(ls dist/xerm-test-linux-*.tar.gz | head -1)
[ -f "$tarball.sha256" ] || fail "no checksum file"
(cd dist && sha256sum -c "$(basename "$tarball").sha256" >/dev/null) || fail "checksum does not verify"

tmp=$(mktemp -d); trap '[ "${dpid:-0}" -gt 0 ] && kill "$dpid" 2>/dev/null; rm -rf "$tmp"' EXIT
tar -C "$tmp" -xzf "$tarball"
dir=$(echo "$tmp"/xerm-test-linux-*)
export HOME="$tmp/home"; mkdir -p "$HOME"
export XERM_SOCKET="$tmp/x.sock" XERM_DATA="$tmp/data" XERM_NOTIFY=0

"$dir/install.sh" --prefix "$HOME/.local" --no-service --no-browser >/dev/null || fail "install.sh failed"
xerm="$HOME/.local/bin/xerm"
[ -x "$xerm" ] || fail "binary not installed"
[ -x "$HOME/.local/bin/xerm-ui" ] || fail "xerm-ui not installed"
[ -f "$HOME/.local/share/xerm/lib/xerm_ui/app.py" ] || fail "window library not installed"
grep -q "^Exec=\"$HOME/.local/bin/xerm-ui\"" "$HOME/.local/share/applications/xerm.desktop" || fail "desktop file Exec not rewritten"

# daemon down: clean failure
out=$("$xerm" status 2>&1 || true)
echo "$out" | grep -q "not running" || fail "expected 'not running', got: $out"

# daemon up against fixtures with fresh mtimes
cp -r testdata/transcripts "$tmp/projects"; find "$tmp/projects" -name '*.jsonl' -exec touch {} +
XERM_PROJECTS="$tmp/projects" XERM_DROPINS="$tmp/none" "$xerm" daemon >"$tmp/daemon.log" 2>&1 &
dpid=$!
for _ in $(seq 1 50); do "$xerm" status --short >/dev/null 2>&1 && break; sleep 0.1; done
short=$("$xerm" status --short)
echo "$short" | grep -q "^Agents" || fail "status --short printed: $short"

# idle memory budget (let the first-scan peak settle)
sleep 12
BUDGET_MB=15 scripts/measure.sh "$dpid" || fail "idle memory over budget"

kill "$dpid"; wait "$dpid" 2>/dev/null || true; dpid=0
"$dir/uninstall.sh" --prefix "$HOME/.local" --no-service >/dev/null || fail "uninstall.sh failed"
[ ! -e "$xerm" ] || fail "uninstall left the binary"
[ ! -e "$HOME/.local/bin/xerm-ui" ] && [ ! -e "$HOME/.local/share/applications/xerm.desktop" ] || fail "uninstall left window files"
echo "PASS: package, install, run, memory budget, uninstall"
