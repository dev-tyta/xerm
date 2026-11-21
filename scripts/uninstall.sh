#!/usr/bin/env bash
# xerm uninstaller.  Usage: ./uninstall.sh [--prefix DIR] [--no-service] [--purge]
#   --purge   also delete xerm's data (~/.local/share/xerm); agent transcripts are never touched
set -euo pipefail
prefix="$HOME/.local"; service=1; purge=0
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) prefix="$2"; shift ;;
    --no-service) service=0 ;;
    --purge) purge=1 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
# undo the shell function and the status-line tap while the binary still exists
if [ -x "$prefix/bin/xerm" ]; then
  "$prefix/bin/xerm" shell-init uninstall >/dev/null 2>&1 || true
  "$prefix/bin/xerm" panel uninstall >/dev/null 2>&1 || true
  for d in "$HOME/.claude" "$HOME"/.claude-*; do
    [ -f "$d/settings.json" ] && XERM_CLAUDE_SETTINGS="$d/settings.json" "$prefix/bin/xerm" tap uninstall >/dev/null 2>&1 || true
  done
fi
if [ "$service" = 1 ] && command -v systemctl >/dev/null 2>&1; then
  systemctl --user disable --now xerm.service 2>/dev/null || true
  rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/xerm.service"
  systemctl --user daemon-reload 2>/dev/null || true
fi
rm -rf "$HOME/.claude/skills/xerm-demo"
rm -f "$prefix/bin/xerm" "$prefix/bin/xerm-ui" "$prefix/share/applications/xerm.desktop" "$prefix/share/applications/xerm-browser.desktop" "$prefix/share/applications/xerm-docs.desktop" "$prefix/share/nemo/actions/xerm-open.nemo_action" "$prefix/bin/xerm-preview"
rm -rf "$prefix/share/xerm"
if [ "$purge" = 1 ]; then rm -rf "${XERM_DATA:-$HOME/.local/share/xerm}"; fi
echo "xerm removed"
