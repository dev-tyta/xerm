#!/usr/bin/env bash
# Stage xerm with made-up agents in a throw-away HOME and a virtual display, so a demo never shows real projects.
#   scripts/demo/stage.sh start    prints the staging folder; everything runs under it
#   scripts/demo/stage.sh stop DIR stops only the processes that start recorded in DIR/pids
# Needs: Xvfb, tmux, python3-gi, go. Nothing outside DIR is touched; your own xerm keeps running.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
N=${XERM_DEMO_DISPLAY:-:77}
unset TMUX XERM_AGENT XERM_NOTIFY XERM_SESSION  # TMUX: otherwise tmux would use your real server instead of the staged one
#  # an agent session that started this script would otherwise appear on the demo Board
export PATH="$HOME/.local/go/bin:$PATH"  # the real HOME, before it is replaced below

if [ "${1:-start}" = stop ]; then
  D=${2:?usage: stage.sh stop DIR}
  [ -f "$D/pids" ] && while read -r p; do pkill -P "$p" 2>/dev/null || true; kill "$p" 2>/dev/null || true; done < "$D/pids"
  exit 0
fi

D=$(mktemp -d /tmp/xerm-demo.XXXXXX)
export HOME="$D/home" XDG_RUNTIME_DIR="$D/run" XDG_CONFIG_HOME="$D/home/.config" XDG_DATA_HOME="$D/home/.local/share" DISPLAY="$N" TMUX_TMPDIR="$D/run" PATH="$D/bin:$PATH" XERM_SOCKET="$D/run/xerm.sock" NO_AT_BRIDGE=1 GTK_USE_PORTAL=0
mkdir -p "$D/bin" "$D/run" "$HOME/.agent-tracker" "$HOME/.config" "$HOME/.local/share"; chmod 700 "$D/run"
(cd "$repo" && go build -o "$D/bin/xerm" ./cmd/xerm)
cp "$repo/scripts/xerm-ui" "$D/bin/xerm-ui"; ln -s "$repo/lib" "$D/lib"
python3 - <<'PY'
import json, os, time
now = time.time(); home = os.environ["HOME"]
agents = [
 ("payments-api", "main", "waiting", "Delete the build/ folder and reinstall?", "Fix the refund handler", 40, [("Reproduce the refund bug", "completed"), ("Patch the handler", "in_progress"), ("Add a regression test", "pending")]),
 ("docs-site", "docs/guide", "working", "Rewriting the install page", "Write the install guide", 5, [("Draft the steps", "completed"), ("Add screenshots", "in_progress")]),
 ("mobile-app", "feat/login", "working", "Running the test suite", "Add biometric login", 20, [("Wire the prompt", "completed"), ("Run tests", "in_progress")]),
 ("data-pipeline", "main", "idle", "", "Speed up the nightly import", 5400, []),
 ("infra", "release", "done", "Deployed v2.4 to staging", "Ship the staging release", 900, [("Build", "completed"), ("Deploy", "completed")]),
]
for i, (proj, branch, st, now_txt, title, age, tasks) in enumerate(agents):
    cwd = os.path.join(home, "projects", proj); os.makedirs(cwd, exist_ok=True)
    json.dump({"agent": "claude", "id": "demo-%d" % i, "cwd": cwd, "branch": branch, "status": st, "title": title, "now": now_txt,
               "updated": now - age, "tool_calls": 30 + 11 * i, "tasks": [{"subject": s, "status": t} for s, t in tasks]},
              open(os.path.join(home, ".agent-tracker", "demo-%d.json" % i), "w"))
PY
cd "$D"  # the window names a project after its working folder, so start from the staging folder
# a stand-in for the waiting agent: it shows a real-looking permission prompt in a tmux pane and carries on once it is answered
cat > "$D/fake-agent.sh" <<'FA'
#!/usr/bin/env bash
dropin="$HOME/.agent-tracker/demo-0.json"
clear
printf '\n  payments-api · fixing the refund handler\n\n'
printf ' ╭──────────────────────────────────────────────────────╮\n'
printf ' │ Bash command                                         │\n'
printf ' │                                                      │\n'
printf ' │   rm -rf build/ && npm ci                            │\n'
printf ' │   Delete the build folder and reinstall packages     │\n'
printf ' │                                                      │\n'
printf ' │ Do you want to proceed?                              │\n'
printf ' │ ❯ 1. Yes                                             │\n'
printf ' │   2. No, and tell Claude what to do differently      │\n'
printf ' ╰──────────────────────────────────────────────────────╯\n'
printf '   Esc to cancel\n'
read -rsn1 k
if [ "$k" = 1 ]; then
  python3 - "$dropin" <<'PY'
import json, sys, time
p = sys.argv[1]; d = json.load(open(p)); d["status"] = "working"; d["now"] = "Reinstalling packages"; d["updated"] = time.time(); json.dump(d, open(p, "w"))
PY
  clear; printf '\n  ● Running rm -rf build/ && npm ci\n'
  for i in 1 2 3 4 5 6 7 8 9 10 11 12; do sleep 1.2; printf '    added %d packages\n' $((i*17)); done
fi
sleep 600
FA
chmod +x "$D/fake-agent.sh"
mkdir -p "$XDG_DATA_HOME/xerm"
tmux new-session -d -s demo-pay -x 100 -y 30 -c "$HOME/projects/payments-api" "$D/fake-agent.sh"
printf '{"panes":[{"tmux":"demo-pay","cwd":"%s","sid":"demo-0"}]}' "$HOME/projects/payments-api" > "$XDG_DATA_HOME/xerm/panes.json"
# a few queued tasks, so the Tasks page is not empty
mkdir -p "$HOME/.config/gtk-3.0"; printf '[Settings]\ngtk-enable-tooltips=false\n' > "$HOME/.config/gtk-3.0/settings.ini"  # tooltips draw as black boxes without a window manager
tmux set-option -g status off  # the status bar would show this computer's name
Xvfb "$N" -screen 0 1200x720x24 >/dev/null 2>&1 & echo $! >> "$D/pids"
sleep 1
env -i HOME="$HOME" PATH="$PATH" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" XDG_CONFIG_HOME="$XDG_CONFIG_HOME" XDG_DATA_HOME="$XDG_DATA_HOME" XERM_SOCKET="$XERM_SOCKET" TMUX_TMPDIR="$TMUX_TMPDIR" LANG=C.UTF-8 "$D/bin/xerm" daemon >"$D/daemon.log" 2>&1 & echo $! >> "$D/pids"
sleep 1.5
for t in "Upgrade dependencies|payments-api" "Write release notes for v2.4|docs-site" "Fix the flaky login test|mobile-app"; do
  XERM_SOCKET="$XERM_SOCKET" "$D/bin/xerm" task add --title "${t%%|*}" --prompt "${t%%|*}" --project "$HOME/projects/${t##*|}" >/dev/null 2>&1 || true
done
# its own D-Bus session: xerm-ui is single-instance, and without this it would hand off to your real window
env -i HOME="$HOME" PATH="$PATH" DISPLAY="$DISPLAY" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" XDG_CONFIG_HOME="$XDG_CONFIG_HOME" XDG_DATA_HOME="$XDG_DATA_HOME" XERM_SOCKET="$XERM_SOCKET" TMUX_TMPDIR="$TMUX_TMPDIR" NO_AT_BRIDGE=1 GTK_USE_PORTAL=0 LANG=C.UTF-8 dbus-run-session -- "$D/bin/xerm-ui" >"$D/ui.log" 2>&1 & echo $! >> "$D/pids"
sleep 4
echo "$D"
