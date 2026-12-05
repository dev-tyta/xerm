#!/usr/bin/env bash
# Show an agent on the xerm Board. Any tool can call this.
# Usage: report.sh ID PROJECT_DIR STATUS "what it is doing now" ["title"]
#   STATUS is one of: working, waiting, done, idle.   Needs: python3 (only to write valid JSON).
set -euo pipefail
id=${1:?id}; cwd=${2:?project dir}; status=${3:?status}; now=${4:-}; title=${5:-}
dir=${XERM_DROPINS:-$HOME/.agent-tracker}
mkdir -p "$dir"
python3 - "$dir/$id.json" "$id" "$cwd" "$status" "$now" "$title" <<'PY'
import json, os, sys, time
path, id_, cwd, status, now, title = sys.argv[1:7]
doc = {"agent": os.environ.get("AGENT_NAME", "agent"), "id": id_, "cwd": os.path.abspath(cwd), "status": status, "now": now, "title": title, "updated": time.time()}
tmp = path + ".tmp"
json.dump(doc, open(tmp, "w"))
os.replace(tmp, path)  # the daemon never reads a half-written file
PY
