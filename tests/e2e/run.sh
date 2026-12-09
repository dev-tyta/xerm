#!/usr/bin/env bash
# Runs the agent front-end review end to end on the built-in WebKit browser in a throwaway display, with its own daemon, window and data folder.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/go/bin:$PATH"
work=$(mktemp -d); trap 'cp "$work/ui.log" /tmp/e2e-ui.log 2>/dev/null; kill $(jobs -p) 2>/dev/null; rm -rf "$work"' EXIT
go build -o "$work/xerm" ./cmd/xerm
export XERM_SOCKET="$work/xerm.sock" XERM_DATA="$work/data" XERM_TEST_MODE=1 XERM_BROWSER_ALLOW='*' XDG_RUNTIME_DIR="$work"
mkdir -p "$XERM_DATA/browser"; chmod 700 "$work"
echo '{"browser_engine": "webkit"}' > "$XERM_DATA/browser/settings.json"  # this run covers the built-in WebKit browser; run-chromium.sh covers Chromium
(cd tests/e2e/flawed_site && python3 -m http.server 8765 --bind 127.0.0.1 >/dev/null 2>&1) &
"$work/xerm" daemon >"$work/daemon.log" 2>&1 &
sleep 2
GTK_USE_PORTAL=0 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- bash -c '
  python3 -c "import sys; sys.path.insert(0, \"lib\"); from xerm_ui.app import main; sys.exit(main([]))" >"'$work'/ui.log" 2>&1 &
  sleep 6
  python3 tests/e2e/agent_frontend_review.py "'$work'/xerm" http://127.0.0.1:8765/
'
