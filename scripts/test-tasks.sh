#!/usr/bin/env bash
# Acceptance: a queued task must not start until approved. Fake tmux/systemd-run record what would run.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
T=$(mktemp -d); trap 'kill ${dpid:-0} 2>/dev/null || true; rm -rf "$T"' EXIT
CGO_ENABLED=0 go build -o "$T/xerm" ./cmd/xerm
mkdir -p "$T/fake" "$T/proj" "$T/projects" "$T/drop"
cat > "$T/fake/tmux" <<'F'
#!/bin/sh
echo "$@" >> "$FAKE_LOG"
[ "$1" = has-session ] && exit 1
exit 0
F
chmod +x "$T/fake/tmux"
export FAKE_LOG="$T/calls.log" PATH="$T/fake:$PATH"
export XERM_SOCKET="$T/x.sock" XERM_DATA="$T/data" XERM_PROJECTS="$T/projects" XERM_DROPINS="$T/drop" XERM_NOTIFY=0
"$T/xerm" daemon >"$T/d.log" 2>&1 & dpid=$!
for _ in $(seq 50); do [ -S "$T/x.sock" ] && break; sleep 0.1; done
id=$("$T/xerm" task add --title "Nightly tests" --prompt "run the tests" --project "$T/proj" --done-when "all green" | cut -d' ' -f1)
"$T/xerm" task queue "$id" >/dev/null
sleep 7   # two daemon ticks
[ ! -s "$FAKE_LOG" ] || { echo "FAIL: started before approval:"; cat "$FAKE_LOG"; exit 1; }
out=$("$T/xerm" task approve "$id" 2>&1 || true); echo "approve said: $out"; echo "$out" | grep -q running || { echo "FAIL: approve did not report running"; exit 1; }
grep -q "^new-session -d -s sub-claude-proj-1" "$FAKE_LOG" || { echo "FAIL: no tmux new-session"; cat "$FAKE_LOG"; exit 1; }
grep -q "Done when: all green" "$FAKE_LOG" || { echo "FAIL: done-when missing from prompt"; exit 1; }
"$T/xerm" task approve "$id" >/dev/null 2>&1 && { echo "FAIL: second approve should be refused"; exit 1; }
echo "PASS: task waits for approval, then launches once"
