#!/usr/bin/env bash
# Install the Go toolchain to ~/.local/go (no sudo). Verifies the published sha256.
set -euo pipefail
ver="${GO_VERSION:-go1.27.4}"
case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64|arm64) arch=arm64 ;; *) echo "unsupported arch" >&2; exit 1 ;; esac
dest="$HOME/.local/go"
if [ -x "$dest/bin/go" ] && "$dest/bin/go" version | grep -q "$ver"; then echo "$ver already installed"; exit 0; fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
file="$ver.linux-$arch.tar.gz"
curl -fsSL -o "$tmp/$file" "https://go.dev/dl/$file"
want=$(curl -fsSL 'https://go.dev/dl/?mode=json&include=all' | python3 -c "
import sys,json
for r in json.load(sys.stdin):
    for f in r['files']:
        if f['filename']=='$file': print(f['sha256']); raise SystemExit")
got=$(sha256sum "$tmp/$file" | cut -d' ' -f1)
[ "$want" = "$got" ] || { echo "checksum mismatch" >&2; exit 1; }
rm -rf "$dest"; mkdir -p "$(dirname "$dest")"
tar -C "$tmp" -xzf "$tmp/$file" && mv "$tmp/go" "$dest"
echo "installed $("$dest/bin/go" version)"
