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
mkdir -p "$out/bin" "$out/share/systemd/user" "$out/share/applications" "$out/lib/sublime" "$out/lib/cinnamon" "$out/lib/xerm_ui"
CGO_ENABLED=0 GOOS=linux GOARCH="$arch" go build -trimpath -ldflags "-s -w" -o "$out/bin/xerm" ./cmd/xerm
cp share/xerm.service "$out/share/systemd/user/xerm.service"
cp scripts/xerm-ui "$out/bin/xerm-ui"; chmod +x "$out/bin/xerm-ui"
mkdir -p "$out/share/icons"; cp -r share/icons/hicolor "$out/share/icons/"
mkdir -p "$out/share/skills"; cp -r share/skills/. "$out/share/skills/"
cp share/xerm.desktop "$out/share/applications/xerm.desktop"
cp share/xerm-browser.desktop "$out/share/applications/xerm-browser.desktop"
cp share/xerm-docs.desktop "$out/share/applications/xerm-docs.desktop"
cp share/xerm-open.nemo_action "$out/share/applications/xerm-open.nemo_action"
cp scripts/xerm-preview "$out/bin/xerm-preview"; chmod +x "$out/bin/xerm-preview"
find lib/xerm_ui -name "*.py" -exec cp {} "$out/lib/xerm_ui/" \;
mkdir -p "$out/electron"; cp electron/*.js electron/*.html electron/*.css electron/package.json electron/package-lock.json electron/get-electron.py "$out/electron/"  # the Chromium browser (Electron itself is fetched by the installer)
if [ -d lib/sublime ]; then cp -r lib/sublime/. "$out/lib/sublime/"; fi
if [ -d lib/cinnamon ]; then cp -r lib/cinnamon/. "$out/lib/cinnamon/"; fi
cp scripts/install.sh scripts/uninstall.sh "$out/"
chmod +x "$out/install.sh" "$out/uninstall.sh"
cp README.md INSTALL.md LICENSE CHANGELOG.md "$out/"
mkdir -p "$out/docs"
cp docs/*.md "$out/docs/" 2>/dev/null || true
echo "$ver" > "$out/VERSION"
tar -C dist -czf "dist/$name.tar.gz" "$name"
(cd dist && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
echo "dist/$name.tar.gz"
