#!/usr/bin/env bash
# Build dist/xerm-<version>-linux-<arch>.tar.gz (+ .sha256). Env: VERSION, GOARCH.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
ver="${VERSION:-$(git describe --tags --always --dirty 2>/dev/null || echo 0.1.0)}"
arch="${GOARCH:-$(go env GOARCH)}"
name="xerm-$ver-linux-$arch"
out="dist/$name"
rm -rf "$out" "dist/$name.tar.gz" "dist/$name.tar.gz.sha256"
mkdir -p "$out/bin" "$out/share/systemd/user" "$out/lib/sublime"
CGO_ENABLED=0 GOOS=linux GOARCH="$arch" go build -trimpath -ldflags "-s -w" -o "$out/bin/xerm" ./cmd/xerm
cp share/xerm.service "$out/share/systemd/user/xerm.service"
if [ -d lib/sublime ]; then cp -r lib/sublime/. "$out/lib/sublime/"; fi
cp scripts/install.sh scripts/uninstall.sh "$out/"
chmod +x "$out/install.sh" "$out/uninstall.sh"
tar -C dist -czf "dist/$name.tar.gz" "$name"
(cd dist && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
echo "dist/$name.tar.gz"
