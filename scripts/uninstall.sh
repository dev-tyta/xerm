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
if [ "$service" = 1 ] && command -v systemctl >/dev/null 2>&1; then
  systemctl --user disable --now xerm.service 2>/dev/null || true
  rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/xerm.service"
  systemctl --user daemon-reload 2>/dev/null || true
fi
rm -f "$prefix/bin/xerm" "$prefix/bin/xerm-ui" "$prefix/share/applications/xerm.desktop"
rm -rf "$prefix/share/xerm"
if [ "$purge" = 1 ]; then rm -rf "${XERM_DATA:-$HOME/.local/share/xerm}"; fi
echo "xerm removed"
