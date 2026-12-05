# Roadmap

xerm's job: show which of your AI coding agents needs you, and let you answer safely. The plan below keeps that job small and sharp before adding reach. Dates are intentions, not promises. Pick anything marked `help wanted` from the issues.

## v0.2: safe to try (next)
- Install and first run verified on a clean Debian, Ubuntu and Mint VM, including the Chromium download.
- Window memory down from about 120 MB to under 100 MB when freshly opened.
- A first-run tour inside the window, and `xerm doctor` that says how to fix each failing line.
- Wayland: clear fallback when the browser cannot embed, and a test for it.

## v0.3: beyond Claude Code
- Documented drop-in format (done), plus adapters for Codex, Gemini CLI and OpenCode.
- Per-agent approval policy: which commands may be approved in bulk, which never.
- Packages for more distros (RPM, AUR) and an AppImage or Flatpak.

## v0.4: away from the desk
- The phone page tested on real phones, with an install guide.
- Notifications through ntfy and KDE Connect, with quiet hours.
- A shared Board for a small team over Tailscale (read-only first).

## v0.5: native Wayland
- A window that does not depend on X11 embedding.

## v1.0: trust
- Stable drop-in and MCP interfaces with a deprecation policy.
- Signed releases and an outside security review.
- A docs site with a page per feature.

## Not planned
- macOS and Windows ports. xerm relies on systemd, tmux and GTK, so a port would be a rewrite. We will revisit after v1.0 if there is demand.
- Telemetry of any kind. Privacy is part of the point.
