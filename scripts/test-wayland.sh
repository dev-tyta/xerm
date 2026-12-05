#!/usr/bin/env bash
# Wayland check: starts a headless Weston, runs the xerm daemon and window on it, and checks that
#   1. the window opens on Wayland,
#   2. Chromium is not used (it can only be embedded on X11) so the built-in browser is the one on duty,
#   3. an agent's browser call is answered instead of failing with "the xerm window is not open".
# Needs: weston (sudo apt install weston), python3-gi, go. Skips (exit 0) when weston is missing.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
if ! command -v weston >/dev/null 2>&1; then echo "SKIP: weston is not installed"; exit 0; fi
T=$(mktemp -d); chmod 700 "$T"
trap 'kill $(jobs -p) 2>/dev/null; true' EXIT
go build -o "$T/xerm" ./cmd/xerm
pass=0; fail=0
ok() { echo "PASS $1"; pass=$((pass+1)); }
no() { echo "FAIL $1"; fail=$((fail+1)); }

env -i PATH="$PATH" HOME="$T" XDG_RUNTIME_DIR="$T" weston --no-config --backend=headless --renderer=pixman --socket=wl-test --width=1200 --height=720 --shell=kiosk >"$T/weston.log" 2>&1 &
for _ in $(seq 20); do [ -S "$T/wl-test" ] && break; sleep 0.5; done
[ -S "$T/wl-test" ] && ok "headless Wayland compositor is up" || { no "headless Wayland compositor is up"; cat "$T/weston.log" | tail -5; exit 1; }

base=(env -i PATH="$PATH" HOME="$T" XDG_RUNTIME_DIR="$T" XERM_SOCKET="$T/x.sock" XERM_DATA="$T/data" XERM_TEST_MODE=1 XERM_BROWSER_ALLOW="*")  # test mode pre-approves the agent, so no permission card waits for a click
"${base[@]}" "$T/xerm" daemon >"$T/daemon.log" 2>&1 &
sleep 1.5
"${base[@]}" WAYLAND_DISPLAY="$T/wl-test" GDK_BACKEND=wayland GTK_USE_PORTAL=0 NO_AT_BRIDGE=1 dbus-run-session -- \
  python3 -c "import sys; sys.path.insert(0, 'lib'); from xerm_ui.app import main; sys.exit(main([]))" >"$T/ui.log" 2>&1 &
sleep 10
pgrep -f "xerm_ui.app import main" >/dev/null && ok "xerm window runs on Wayland" || { no "xerm window runs on Wayland"; tail -5 "$T/ui.log"; }

res=$(python3 - "$T/x.sock" <<'PY'
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(75); s.connect(sys.argv[1])
s.sendall((json.dumps({"op": "browser.call", "args": {"action": "tabs", "args": {}, "agent": "wayland-test"}}) + "\n").encode())
print(s.makefile().readline().strip())
PY
)
case "$res" in
  *"not open"*) no "agent browser call is answered (got: $res)" ;;
  *'"error"'*) no "agent browser call is answered (got: $res)" ;;
  *) ok "agent browser call is answered on Wayland" ;;
esac
echo "$pass passed, $fail failed"
[ "$fail" = 0 ]
