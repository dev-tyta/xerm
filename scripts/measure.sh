#!/usr/bin/env bash
# Report a process's resident memory and fail if it exceeds BUDGET_MB (default 15).
# Usage: scripts/measure.sh [pid]   (default: the running `xerm daemon`)
set -euo pipefail
pid="${1:-$(pgrep -f 'xerm daemon' | head -1)}"
[ -n "$pid" ] && [ -r "/proc/$pid/status" ] || { echo "no such process" >&2; exit 2; }
kb=$(awk '/^VmRSS:/ {print $2}' "/proc/$pid/status")
mb=$(awk -v k="$kb" 'BEGIN{printf "%.1f", k/1024}')
budget="${BUDGET_MB:-15}"
echo "xerm daemon RSS: ${mb} MB (budget ${budget} MB)"
awk -v m="$mb" -v b="$budget" 'BEGIN{exit !(m+0 <= b+0)}'
