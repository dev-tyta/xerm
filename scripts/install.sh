#!/usr/bin/env bash
# xerm installer.  Usage: ./install.sh [--prefix DIR] [--apt] [--no-service] [--no-browser]
#   --prefix DIR   install under DIR (default ~/.local)
#   --apt          install missing system packages with sudo apt
#   --no-service   do not enable the systemd user service
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
prefix="$HOME/.local"; apt=0; service=1; browser=1
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) prefix="$2"; shift ;;
    --apt) apt=1 ;;
    --no-service) service=0 ;;
    --no-browser) browser=0 ;;  # skip fetching Electron (about 100 MB); xerm then uses its built-in WebKit browser
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

# subst_bin PATH: copy stdin to stdout replacing @BIN@ with PATH literally (a prefix may contain # & or spaces).
subst_bin() { BIN="$1" awk '{ while ((i = index($0, "@BIN@")) > 0) $0 = substr($0, 1, i - 1) ENVIRON["BIN"] substr($0, i + 5); print }'; }

missing=()
command -v tmux >/dev/null 2>&1 || missing+=(tmux)
command -v notify-send >/dev/null 2>&1 || missing+=(libnotify-bin)
if ! python3 -c "import gi; gi.require_version('Gtk','3.0'); gi.require_version('Vte','2.91'); import cairo" >/dev/null 2>&1; then
  missing+=(python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-vte-2.91)   # needed by the xerm window (later release)
fi
if [ "${#missing[@]}" -gt 0 ]; then
  echo "Missing system packages: ${missing[*]}"
  if [ "$apt" = 1 ]; then sudo apt install -y "${missing[@]}"
  else echo "Install them with:  sudo apt install -y ${missing[*]}"; fi
fi

install -d "$prefix/bin" "$prefix/share/xerm"
install -m 755 "$here/bin/xerm" "$prefix/bin/xerm"
if [ -f "$here/bin/xerm-ui" ]; then
  install -m 755 "$here/bin/xerm-ui" "$prefix/bin/xerm-ui"
  [ -f "$here/bin/xerm-preview" ] && install -m 755 "$here/bin/xerm-preview" "$prefix/bin/xerm-preview"
  install -d "$prefix/share/xerm/lib/xerm_ui"
  cp "$here/lib/xerm_ui/"*.py "$prefix/share/xerm/lib/xerm_ui/"
  if [ -d "$here/electron" ]; then  # the Chromium browser window: its files, plus Electron itself (copied if already fetched, else npm fetches it)
    install -d "$prefix/share/xerm/electron/test"
    cp "$here/electron/"*.js "$here/electron/"*.html "$here/electron/"*.css "$here/electron/package.json" "$here/electron/package-lock.json" "$here/electron/get-electron.py" "$prefix/share/xerm/electron/"
    if [ -d "$here/electron/node_modules" ]; then rm -rf "$prefix/share/xerm/electron/node_modules"; cp -r "$here/electron/node_modules" "$prefix/share/xerm/electron/"
    elif [ "$browser" = 1 ]; then python3 "$here/electron/get-electron.py" "$prefix/share/xerm/electron" || echo "note: Electron not fetched; the browser page uses the built-in WebKit view"; fi
  fi
  install -d "$prefix/share/applications"
  subst_bin "$prefix/bin/xerm-ui" < "$here/share/applications/xerm.desktop" > "$prefix/share/applications/xerm.desktop"
  if [ -f "$here/share/applications/xerm-browser.desktop" ]; then  # lets xerm take web links; make it the default with: xdg-settings set default-web-browser xerm-browser.desktop
    subst_bin "$prefix/bin/xerm-ui" < "$here/share/applications/xerm-browser.desktop" > "$prefix/share/applications/xerm-browser.desktop"
  fi
  if [ -f "$here/share/applications/xerm-docs.desktop" ]; then  # "Open with xerm" for code, text, Markdown, images, pdf and office files in the file manager
    subst_bin "$prefix/bin/xerm-ui" < "$here/share/applications/xerm-docs.desktop" > "$prefix/share/applications/xerm-docs.desktop"
    update-desktop-database "$prefix/share/applications" >/dev/null 2>&1 || true
  fi
  if [ -f "$here/share/applications/xerm-open.nemo_action" ]; then  # right-click "Open in xerm" in Nemo (Cinnamon's file manager)
    install -d "$prefix/share/nemo/actions"
    subst_bin "$prefix/bin/xerm-ui" < "$here/share/applications/xerm-open.nemo_action" > "$prefix/share/nemo/actions/xerm-open.nemo_action"
  fi
  if [ -d "$here/share/skills" ]; then  # skills for agents (/xerm-demo): copied into each Claude folder that exists, never over an existing copy
    for cfg in "$HOME/.claude" "$HOME"/.claude-*; do
      [ -d "$cfg" ] || continue
      [ -L "$cfg/skills" ] && continue  # a linked skills folder is the default login's: it gets them once
      mkdir -p "$cfg/skills"
      for s in "$here"/share/skills/*/; do [ -e "$cfg/skills/$(basename "$s")" ] || cp -r "$s" "$cfg/skills/"; done
    done
  fi
  if [ -d "$here/share/icons/hicolor" ]; then  # the xerm logo, at every size, for the dock, the window and the launcher
    install -d "$prefix/share/icons"; cp -r "$here/share/icons/hicolor" "$prefix/share/icons/"
    gtk-update-icon-cache -f -t "$prefix/share/icons/hicolor" >/dev/null 2>&1 || true
  fi
  # Plank dock (if you use it): a click on the xerm icon opens the window, or focuses it when it is already open
  plank="${XDG_CONFIG_HOME:-$HOME/.config}/plank/dock1/launchers"
  if [ -d "$plank" ] && ! grep -qs "xerm.desktop" "$plank"/*.dockitem; then
    printf '[PlankDockItemPreferences]\nLauncher=file://%s/share/applications/xerm.desktop\n' "$prefix" > "$plank/08-xerm.dockitem"
    # Plank only shows the items named in its dock-items setting
    k="net.launchpad.plank.dock.settings:/net/launchpad/plank/docks/dock1/"
    cur=$(gsettings get "$k" dock-items 2>/dev/null || true)
    if [ -n "$cur" ] && ! echo "$cur" | grep -q 08-xerm; then
      gsettings set "$k" dock-items "$(python3 -c "import ast,sys; l=ast.literal_eval(sys.argv[1]); l.append('08-xerm.dockitem'); print(l)" "$cur")" 2>/dev/null || true
    fi
  fi
fi
if [ -d "$here/lib/sublime" ]; then cp -r "$here/lib/sublime" "$prefix/share/xerm/"; fi
if [ -d "$here/lib/cinnamon" ]; then
  rm -rf "$prefix/share/xerm/cinnamon"; cp -r "$here/lib/cinnamon" "$prefix/share/xerm/cinnamon"
  # the panel item is only useful if Cinnamon can see it
  if [ -d "$HOME/.local/share/cinnamon/applets" ] || command -v cinnamon >/dev/null 2>&1; then
    install -d "$HOME/.local/share/cinnamon/applets"
    for a in "$here"/lib/cinnamon/*/; do
      [ -d "$a" ] || continue
      name=$(basename "$a")
      [ -e "$HOME/.local/share/cinnamon/applets/$name" ] || cp -r "$a" "$HOME/.local/share/cinnamon/applets/"
    done
  fi
fi

if [ "$service" = 1 ] && command -v systemctl >/dev/null 2>&1; then
  unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$unit_dir"
  subst_bin "$prefix/bin/xerm" < "$here/share/systemd/user/xerm.service" > "$unit_dir/xerm.service"
  systemctl --user daemon-reload
  systemctl --user enable --now xerm.service
  # keep the daemon running when you log out and across reboots (needs no sudo for your own user)
  loginctl enable-linger "$USER" 2>/dev/null || echo "note: could not enable lingering; run: loginctl enable-linger $USER"
fi

echo "xerm installed: $prefix/bin/xerm"
case ":$PATH:" in *":$prefix/bin:"*) ;; *) echo "note: add $prefix/bin to your PATH" ;; esac
echo "next: xerm doctor"
echo "then: xerm shell-init install && claude mcp add --scope user xerm -- xerm mcp"
echo "      (see INSTALL.md for WakaTime, browser, phone, capture and the optional desktop bundle)"
