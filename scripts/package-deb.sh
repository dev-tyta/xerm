#!/usr/bin/env bash
# Build dist/xerm_<version>_<arch>.deb from the release tree. Env: VERSION, GOARCH. Needs dpkg-deb.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/go/bin:$PATH"
ver="${VERSION:-$(git describe --tags --always --dirty 2>/dev/null || echo 0.1.0)}"
ver="${ver#v}"; ver="${ver//-dirty/+dirty}"; case "$ver" in [0-9]*) ;; *) ver="0.1.0~$ver" ;; esac
arch="${GOARCH:-$(go env GOARCH)}"
VERSION="$ver" GOARCH="$arch" scripts/package.sh >/dev/null  # also yields the tarball; release.yml uploads it
src="dist/xerm-$ver-linux-$arch"
root="dist/deb/xerm_${ver}_$arch"
rm -rf "$root"
install -d "$root/DEBIAN" "$root/usr/bin" "$root/usr/share/xerm" "$root/usr/lib/systemd/user" "$root/usr/share/applications" "$root/usr/share/nemo/actions" "$root/usr/share/cinnamon/applets" "$root/usr/share/doc/xerm"
install -m 755 "$src/bin/xerm" "$src/bin/xerm-ui" "$src/bin/xerm-preview" "$root/usr/bin/"
cp -r "$src/lib/xerm_ui" "$root/usr/share/xerm/lib_xerm_ui" && mkdir -p "$root/usr/share/xerm/lib" && mv "$root/usr/share/xerm/lib_xerm_ui" "$root/usr/share/xerm/lib/xerm_ui"
cp -r "$src/electron" "$src/lib/sublime" "$root/usr/share/xerm/"
cp -r "$src/lib/cinnamon" "$root/usr/share/xerm/cinnamon"
cp -r "$src/lib/cinnamon/." "$root/usr/share/cinnamon/applets/"
cp -r "$src/share/icons" "$src/share/skills" "$root/usr/share/" 2>/dev/null || true
sub() { sed 's|"@BIN@"|/usr/bin/'"$2"'|; s|@BIN@|/usr/bin/'"$2"'|' "$1"; }
sub "$src/share/systemd/user/xerm.service" xerm > "$root/usr/lib/systemd/user/xerm.service"
for d in xerm xerm-browser xerm-docs; do sub "$src/share/applications/$d.desktop" xerm-ui > "$root/usr/share/applications/$d.desktop"; done
sub "$src/share/applications/xerm-open.nemo_action" xerm-ui > "$root/usr/share/nemo/actions/xerm-open.nemo_action"
cp "$src/LICENSE" "$root/usr/share/doc/xerm/copyright"; cp "$src/CHANGELOG.md" "$src/README.md" "$root/usr/share/doc/xerm/"
find "$root" -type d -exec chmod 755 {} +; find "$root/usr/share" -type f -exec chmod 644 {} +
cat > "$root/DEBIAN/control" <<C
Package: xerm
Version: $ver
Architecture: $arch
Maintainer: xerm <noreply@users.noreply.github.com>
Section: devel
Priority: optional
Homepage: https://github.com/dev-tyta/xerm
Depends: python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-vte-2.91, gir1.2-webkit2-4.1, gir1.2-gtksource-4, gir1.2-soup-3.0, tmux, libnotify-bin, x11-utils
Recommends: nodejs, npm, git, imagemagick, ffmpeg, poppler-utils
Suggests: libreoffice, tailscale
Description: command center for AI coding agents
 A small Go daemon plus a GTK window that lists every coding agent, shows
 which one needs you, approves prompts, and embeds a Chromium browser the
 agents can drive. Linux desktop (X11 for the embedded browser).
C
cat > "$root/DEBIAN/postinst" <<'C'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
  # Electron (about 100 MB) is fetched here, not shipped; without it xerm falls back to the WebKit browser
  if command -v npm >/dev/null 2>&1; then
    (cd /usr/share/xerm/electron && npm install --no-audit --no-fund --loglevel=error) || echo "xerm: Electron not fetched; the built-in WebKit browser is used" >&2
  fi
  systemctl --global enable xerm.service >/dev/null 2>&1 || true
  update-desktop-database -q /usr/share/applications 2>/dev/null || true
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor 2>/dev/null || true
  echo "xerm: start now with: systemctl --user enable --now xerm.service   then: xerm doctor"
fi
C
cat > "$root/DEBIAN/prerm" <<'C'
#!/bin/sh
set -e
if [ "$1" = remove ] || [ "$1" = purge ]; then systemctl --global disable xerm.service >/dev/null 2>&1 || true; fi
C
cat > "$root/DEBIAN/postrm" <<'C'
#!/bin/sh
set -e
rm -rf /usr/share/xerm/electron/node_modules 2>/dev/null || true
C
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm" "$root/DEBIAN/postrm"
fakeroot dpkg-deb --build "$root" "dist/xerm_${ver}_$arch.deb" >/dev/null
echo "dist/xerm_${ver}_$arch.deb"
