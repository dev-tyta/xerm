#!/usr/bin/env bash
# Installs wireproxy (an open-source userspace WireGuard client that exposes a local SOCKS5 proxy) for xerm's VPN.
# It is built from the official source with Go, into ~/.local/share/xerm/vendor/wireproxy.
set -euo pipefail
dest="${XERM_DATA:-$HOME/.local/share/xerm}/vendor"
mkdir -p "$dest"
if [ -x "$dest/wireproxy" ]; then echo "already installed: $dest/wireproxy"; exit 0; fi
command -v go >/dev/null || { echo "Go is needed once to build it (https://go.dev/dl/), or download a release binary from https://github.com/windtf/wireproxy/releases and save it as $dest/wireproxy"; exit 1; }
GOBIN="$dest" go install github.com/windtf/wireproxy/cmd/wireproxy@latest
echo "installed: $dest/wireproxy"
