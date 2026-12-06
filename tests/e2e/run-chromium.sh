#!/usr/bin/env bash
# End to end on the Chromium (Electron) browser: an agent reviews a deliberately flawed page through the MCP tools, the way
# Claude Code would: xerm mcp -> daemon -> the Electron browser's bridge. Needs: electron/node_modules (npm ci), xvfb, go, python3.
# Test mode pre-approves the agent (XERM_TEST_MODE=1 with XERM_BROWSER_ALLOW), so no permission card waits for a click.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/go/bin:$PATH"
[ -x electron/node_modules/.bin/electron ] || { echo "SKIP: run 'cd electron && npm ci' first"; exit 0; }
work=$(mktemp -d); chmod 700 "$work"
trap 'kill $(jobs -p) 2>/dev/null; cp "$work/electron.log" /tmp/e2e-electron.log 2>/dev/null; true' EXIT
go build -o "$work/xerm" ./cmd/xerm
export XERM_SOCKET="$work/xerm.sock" XERM_DATA="$work/data" XERM_TEST_MODE=1 XERM_BROWSER_ALLOW='*' XDG_RUNTIME_DIR="$work" HOME="$work"
unset TMUX XERM_SESSION XERM_AGENT
mkdir -p "$XERM_DATA"
(cd tests/e2e/flawed_site && python3 -m http.server 8765 --bind 127.0.0.1 >/dev/null 2>&1) &
"$work/xerm" daemon >"$work/daemon.log" 2>&1 &
sleep 2
xvfb-run -a -s "-screen 0 1280x900x24" bash -c '
  electron/node_modules/.bin/electron --no-sandbox --disable-gpu electron >"'$work'/electron.log" 2>&1 &
  for i in $(seq 40); do
    r=$(python3 - "'$work'/xerm.sock" <<PY
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(20); s.connect(sys.argv[1])
s.sendall((json.dumps({"op": "browser.call", "args": {"action": "tabs", "args": {}, "agent": "ready-check"}}) + "\n").encode())
print(s.makefile().readline())
PY
)
    case "$r" in *"not open"*|"") sleep 1 ;; *) echo "browser bridge is up"; break ;; esac
  done
  python3 tests/e2e/agent_frontend_review.py "'$work'/xerm" http://127.0.0.1:8765/
'
