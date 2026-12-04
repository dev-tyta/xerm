#!/usr/bin/env bash
# Build dist/xerm-desktop-<version>.tar.gz (+ .sha256).
#
# The desktop bundle is assembled from desktop/ (scripts, applets, settings, docs) and the
# WhiteSur/Inter assets already installed on this machine. Set ASSETS_FROM to read them from a
# different home directory, or the individual XERM_* variables below.
#
#   VERSION=v0.1.1 scripts/package-desktop.sh
#   INCLUDE_ROTATION=1 scripts/package-desktop.sh   # also bundle the curated photo rotation
#
# Assets (all optional to override):
#   XERM_THEMES     default ~/.themes          (WhiteSur-Dark-solid*)
#   XERM_ICONS      default ~/.local/share/icons (WhiteSur-dark, WhiteSur-cursors)
#   XERM_FONTS      default ~/.local/share/fonts (Inter)
#   XERM_PLANK      default ~/.local/share/plank/themes (WhiteSur)
#   XERM_WALLPAPERS default ~/Pictures/Wallpapers (WhiteSur)
set -euo pipefail
cd "$(dirname "$0")/.."
ver="${VERSION:-$(git describe --tags --always 2>/dev/null || echo v0.1.0)}"
assets_from="${ASSETS_FROM:-$HOME}"
name="xerm-desktop-$ver"
staging="dist/$name"
themes="${XERM_THEMES:-$assets_from/.themes}"
icons="${XERM_ICONS:-$assets_from/.local/share/icons}"
fonts="${XERM_FONTS:-$assets_from/.local/share/fonts}"
plank="${XERM_PLANK:-$assets_from/.local/share/plank/themes}"
wallpapers="${XERM_WALLPAPERS:-$assets_from/Pictures/Wallpapers}"
rotation="${XERM_ROTATION:-$wallpapers/rotation}"

fail=0
need_dir() { [ -d "$1" ] || { echo "missing: $1" >&2; fail=1; }; }
need_dir "$themes/WhiteSur-Dark-solid"
need_dir "$icons/WhiteSur-dark"
need_dir "$icons/WhiteSur-cursors"
need_dir "$fonts/Inter"
need_dir "$plank/WhiteSur"
need_dir "$wallpapers/WhiteSur"
[ "$fail" = 0 ] || { echo "Install the assets first (they are the ones the desktop polish uses), or set the XERM_* paths." >&2; exit 1; }

rm -rf "$staging" "$staging.tar.gz" "$staging.tar.gz.sha256"
mkdir -p "$staging"

# source tree (scripts, applets, units, docs)
cp -a desktop/. "$staging/"
rm -rf "$staging/assets"
mkdir -p "$staging/assets/themes" "$staging/assets/icons" "$staging/assets/fonts" "$staging/assets/plank" \
         "$staging/assets/wallpapers" "$staging/assets/LICENSES"

# documentation for the export itself
[ -f README.md ] && cp README.md "$staging/XERM-README.md"
[ -f INSTALL.md ] && cp INSTALL.md "$staging/XERM-INSTALL.md"

# look
cp -a "$themes/WhiteSur-Dark-solid" "$staging/assets/themes/"
for v in hdpi xhdpi; do
  [ -d "$themes/WhiteSur-Dark-solid-$v" ] && cp -a "$themes/WhiteSur-Dark-solid-$v" "$staging/assets/themes/"
done
cp -a "$icons/WhiteSur-dark" "$staging/assets/icons/"
cp -a "$icons/WhiteSur-cursors" "$staging/assets/icons/"
cp -a "$fonts/Inter" "$staging/assets/fonts/"
cp -a "$plank/WhiteSur" "$staging/assets/plank/"
cp -a "$wallpapers/WhiteSur" "$staging/assets/wallpapers/"

# optional curated photo rotation (larger; attribution included)
if [ "${INCLUDE_ROTATION:-0}" = 1 ] && [ -d "$rotation" ]; then
  mkdir -p "$staging/assets/wallpapers/rotation"
  for p in morning day evening night; do
    [ -d "$rotation/$p" ] && cp -a "$rotation/$p" "$staging/assets/wallpapers/rotation/"
  done
  [ -f "$rotation/CREDITS.txt" ] && cp "$rotation/CREDITS.txt" "$staging/assets/wallpapers/rotation/"
fi

# licences
copy_license() { [ -f "$1" ] && cp "$1" "$staging/assets/LICENSES/$2" || true; }
src="${ASSETS_SRC:-$assets_from/.cache/desktop-src}"
copy_license "$src/WhiteSur-gtk-theme/COPYING" "WhiteSur-gtk-theme-GPL-3.0.txt"
copy_license "$src/WhiteSur-icon-theme/COPYING" "WhiteSur-icon-theme-GPL-3.0.txt"
copy_license "$src/WhiteSur-cursors/LICENSE" "WhiteSur-cursors-GPL-3.0.txt"
copy_license "$src/WhiteSur-wallpapers/LICENSE" "WhiteSur-wallpapers-MIT.txt"
if [ -f "$src/inter-dl/Inter-4.1.zip" ] && command -v unzip >/dev/null 2>&1; then
  unzip -p "$src/inter-dl/Inter-4.1.zip" LICENSE.txt > "$staging/assets/LICENSES/Inter-OFL.txt" 2>/dev/null || true
fi
# the BlurCinnamon extension ships its own licence inside the tree
[ -f "$staging/cinnamon/extensions/BlurCinnamon@klangman/LICENSE" ] && \
  cp "$staging/cinnamon/extensions/BlurCinnamon@klangman/LICENSE" "$staging/assets/LICENSES/BlurCinnamon-GPL-3.0.txt"

# where each asset came from, so a future copy is reproducible
{
  echo "xerm desktop bundle $ver"
  echo "built: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo
  echo "assets read from: $assets_from"
  for d in "$src/WhiteSur-gtk-theme" "$src/WhiteSur-icon-theme" "$src/WhiteSur-cursors" \
           "$src/WhiteSur-wallpapers"; do
    [ -d "$d/.git" ] && printf '%-28s %s\n' "$(basename "$d")" "$(git -C "$d" remote get-url origin 2>/dev/null) @ $(git -C "$d" rev-parse --short HEAD 2>/dev/null)"
  done
  echo
  echo "Licences: assets/LICENSES/. WhiteSur theme, icons and cursor are GPL-3.0; the wallpapers are MIT;"
  echo "Inter is SIL OFL 1.1; Blur Cinnamon is GPL-3.0."
} > "$staging/assets/ASSETS.txt"

echo "$ver" > "$staging/VERSION"
chmod +x "$staging/install.sh" "$staging/uninstall.sh" "$staging/bin/"* "$staging/system/"*.sh 2>/dev/null || true
tar -C dist -czf "dist/$name.tar.gz" "$name"
(cd dist && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
du -h "dist/$name.tar.gz"
echo "dist/$name.tar.gz"
