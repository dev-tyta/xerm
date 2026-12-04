#!/usr/bin/env bash
# Acceptance: real daemon + the GTK window on a virtual display. Checks the window starts, shows the agents,
# a second `xerm focus` reuses it, memory stays under budget, and it exits cleanly.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
command -v xvfb-run >/dev/null || { echo "SKIP: xvfb-run not installed"; exit 0; }
command -v dbus-run-session >/dev/null || { echo "SKIP: dbus-run-session not installed"; exit 0; }
python3 -c "import gi; gi.require_version('Gtk','3.0'); gi.require_version('Vte','2.91')" 2>/dev/null || { echo "SKIP: GTK3/VTE bindings missing"; exit 0; }

T=$(mktemp -d); trap 'kill ${dpid:-0} 2>/dev/null || true; rm -rf "$T"' EXIT
CGO_ENABLED=0 go build -o "$T/xerm" ./cmd/xerm
mkdir -p "$T/projects" "$T/drop"
now=$(date +%s)
echo "{\"agent\":\"claude\",\"id\":\"agent-one\",\"cwd\":\"/tmp/demo-one\",\"status\":\"waiting\",\"now\":\"Bash: go test ./...\",\"updated\":$now}" > "$T/drop/one.json"
echo "{\"agent\":\"claude\",\"id\":\"agent-two\",\"cwd\":\"/tmp/demo-two\",\"status\":\"working\",\"updated\":$now}" > "$T/drop/two.json"
export XERM_SOCKET="$T/x.sock" XERM_PROJECTS="$T/projects" XERM_DROPINS="$T/drop" XERM_DATA="$T/data" XERM_NOTIFY=0
"$T/xerm" daemon >"$T/daemon.log" 2>&1 & dpid=$!
for _ in $(seq 50); do [ -S "$T/x.sock" ] && break; sleep 0.1; done
[ -S "$T/x.sock" ] || { echo "FAIL: daemon socket missing"; cat "$T/daemon.log"; exit 1; }

cat > "$T/run.sh" <<'INNER'
set -e
scripts/xerm-ui & ui=$!
sleep 5
kill -0 $ui || { echo "FAIL: window exited early"; exit 1; }
rss=$(awk '/VmRSS/ {print int($2/1024)}' /proc/$ui/status)
echo "window RSS: ${rss} MB (budget 130 MB under Xvfb; the real window runs near 70)"
[ "$rss" -lt 130 ] || { echo "FAIL: over memory budget"; exit 1; }
# a second focus must activate this window, not start another
PATH="$XERM_BIN:$PATH" xerm focus
sleep 1
n=$(pgrep -fc "^python3 scripts/xerm-ui" || true)
[ "$n" -le 1 ] || { echo "FAIL: focus started another window ($n)"; exit 1; }
xwd -root -silent -out "$XERM_SHOT" 2>/dev/null || true
kill -TERM $ui
for _ in $(seq 30); do kill -0 $ui 2>/dev/null || break; sleep 0.1; done
kill -0 $ui 2>/dev/null && { echo "FAIL: did not exit on SIGTERM"; exit 1; }
echo OK
INNER
export XERM_BIN="$T" XERM_SHOT="${XERM_SHOT:-$T/shot.xwd}"
out=$(xvfb-run -a -s "-screen 0 1280x800x24" dbus-run-session -- bash "$T/run.sh" 2>&1) || { echo "$out"; exit 1; }
echo "$out"
echo "$out" | grep -q '^OK$' && echo "PASS: window starts, stays small, focus reuses it, exits cleanly"

# keys typed into the embedded terminal must reach it (window shortcuts must not steal them)
cat > "$T/keys.sh" <<'INNER'
python3 -B tests/ui/gtk_keys_check.py
INNER
GTK_USE_PORTAL=0 timeout 60 xvfb-run -a -s "-screen 0 1280x800x24" dbus-run-session -- bash "$T/keys.sh" 2>&1 | grep -E "^typed=" | grep -q "typed='1234/' stayed_on_agent=True" \
  && echo "PASS: digits typed into the terminal reach it" || { echo "FAIL: terminal did not receive typed keys"; exit 1; }

# the file browser lists the project and the preview opens beside the terminal
GTK_USE_PORTAL=0 timeout 60 xvfb-run -a -s "-screen 0 1280x800x24" dbus-run-session -- python3 -B tests/ui/gtk_preview_check.py 2>&1 | grep -q "^preview ok=True" \
  && echo "PASS: file browser and side-by-side preview work" || { echo "FAIL: file browser or preview"; exit 1; }

# the settings window fills from the daemon and saves a changed switch
GTK_USE_PORTAL=0 timeout 60 xvfb-run -a -s "-screen 0 1280x800x24" dbus-run-session -- python3 -B tests/ui/gtk_settings_check.py 2>&1 | grep -q "^settings filled=True saved=True" \
  && echo "PASS: settings window fills and saves" || { echo "FAIL: settings window"; exit 1; }

# markdown tables and Mermaid diagrams render; an HTML page's script runs only when switched on
# (needs WebKit; uses $MERMAID_JS when set, otherwise this check reports "skip")
GTK_USE_PORTAL=0 timeout 90 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_web_check.py 2>&1 | grep -qE "^web ok=(True|skip)" \
  && echo "PASS: markdown, diagrams and scripts in the preview" || { echo "FAIL: web preview"; exit 1; }

# long top-bar text never widens the window past the screen
GTK_USE_PORTAL=0 timeout 60 xvfb-run -a -s "-screen 0 1920x1080x24" dbus-run-session -- python3 -B tests/ui/gtk_size_check.py 2>&1 | grep -q "^size ok=True" \
  && echo "PASS: window size stays bounded" || { echo "FAIL: window grows with long text"; exit 1; }

# the built-in terminal opens in the project folder with its virtual environment active
GTK_USE_PORTAL=0 timeout 60 xvfb-run -a -s "-screen 0 1280x800x24" dbus-run-session -- python3 -B tests/ui/gtk_shell_check.py 2>&1 | grep -q "^shell ok=True" \
  && echo "PASS: built-in terminal and virtual environment" || { echo "FAIL: built-in terminal"; exit 1; }
GTK_USE_PORTAL=0 timeout 90 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_agent_browser_check.py 2>&1 | grep -q "^agent ok=True" \
  && echo "PASS: agent can read, type, click and screenshot a page in the background browser" || { echo "FAIL: agent browser"; exit 1; }
GTK_USE_PORTAL=0 timeout 90 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_browser_check.py 2>&1 | grep -q "^browser ok=True" \
  && echo "PASS: browser tabs unload and wake, shortcuts, sign-in popups, meetings to Chrome" || { echo "FAIL: browser page"; exit 1; }
GTK_USE_PORTAL=0 timeout 90 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_embed_check.py 2>&1 | grep -q "^embed ok=True" \
  && echo "PASS: a call window is held inside a tab, follows its size and closes politely" || { echo "FAIL: embedding"; exit 1; }
GTK_USE_PORTAL=0 timeout 120 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_pages_check.py 2>&1 | grep -q "^pages ok=True" \
  && echo "PASS: new tab, error page, sign-in cards, previews and themes inside xerm" || { echo "FAIL: xerm pages"; exit 1; }
GTK_USE_PORTAL=0 timeout 170 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_features_check.py 2>&1 | grep -q "^features ok=True" \
  && echo "PASS: find, zoom, downloads, reading view, ad filter, login saving, page to task" || { echo "FAIL: features"; exit 1; }
GTK_USE_PORTAL=0 timeout 170 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_agent_steps_check.py 2>&1 | grep -q "^steps ok=True" \
  && echo "PASS: agent steps, avatars, live view and pause" || { echo "FAIL: steps"; exit 1; }
GTK_USE_PORTAL=0 timeout 170 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_icons_check.py 2>&1 | grep -q "^icons ok=True" \
  && echo "PASS: site icons and logos on tabs" || { echo "FAIL: icons"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_groups_check.py 2>&1 | grep -q "^groups ok=True" \
  && echo "PASS: tab groups: group, collapse, rename, close, survive restart" || { echo "FAIL: groups"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_dev_check.py 2>&1 | grep -q "^dev ok=True" \
  && echo "PASS: dev servers on the Board" || { echo "FAIL: dev"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_palette_check.py 2>&1 | grep -q "^palette ok=True" \
  && echo "PASS: command palette" || { echo "FAIL: palette"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_docs_check.py 2>&1 | grep -q "^docs ok=True" \
  && echo "PASS: Documents page edits code, previews Markdown, shows images and office files" || { echo "FAIL: docs"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1280x900x24" dbus-run-session -- python3 -B tests/ui/gtk_private_check.py 2>&1 | grep -q "^private ok=True" \
  && echo "PASS: private window keeps nothing; memory pressure unloads tabs" || { echo "FAIL: private"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_agent_tools_check.py 2>&1 | grep -q "^agent-tools ok=True" \
  && echo "PASS: agent sidebar shows changes and plan; terminal text is searchable" || { echo "FAIL: agent tools"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_docs_tools_check.py 2>&1 | grep -q "^docs-tools ok=True" \
  && echo "PASS: documents: hidden files, replace, rename follows, jump to line" || { echo "FAIL: docs tools"; exit 1; }
if [ -x electron/node_modules/.bin/electron ]; then (cd electron && ELECTRON_RUN_AS_NODE=1 ./node_modules/.bin/electron --test test/*.test.js >/tmp/xerm-electron-tests.log 2>&1) \
  && echo "PASS: browser unit tests" || { echo "FAIL: browser unit tests"; tail -20 /tmp/xerm-electron-tests.log; exit 1; }; fi
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_menu_check.py 2>&1 | grep -q "^menu ok=True" \
  && echo "PASS: the Commands menu has every menu and the pages" || { echo "FAIL: menu"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_rail_check.py 2>&1 | grep -q "^rail ok=True" \
  && echo "PASS: sidebar hides, reorders and remembers" || { echo "FAIL: rail"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_rail_drag_check.py 2>&1 | grep -q "^rail-drag ok=True" \
  && echo "PASS: dragging a sidebar icon with the mouse reorders it" || { echo "FAIL: rail drag"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_files_live_check.py 2>&1 | grep -q "^files ok=True" \
  && echo "PASS: file tree follows the disk; double-click opens" || { echo "FAIL: files live"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_notes_check.py 2>&1 | grep -q "^notes ok=True" \
  && echo "PASS: notes on the Tasks page are saved for agents" || { echo "FAIL: notes"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_capture_check.py 2>&1 | grep -q "^capture ok=True" \
  && echo "PASS: screenshot and screen recording" || { echo "FAIL: capture"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_capture_agent_check.py 2>&1 | grep -q "^capture-agent ok=True" \
  && echo "PASS: agents can screenshot and record, with permission" || { echo "FAIL: capture agent"; exit 1; }
GTK_USE_PORTAL=0 timeout 300 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- python3 -B tests/ui/gtk_passkey_check.py 2>&1 | grep -q "^passkey ok=True" \
  && echo "PASS: passkey requests offer Chrome" || { echo "FAIL: passkey"; exit 1; }
