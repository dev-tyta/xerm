# Changelog

## 0.1.1

Security and reach.

- **Security**: Electron 36 to 42.11.18, clearing 28 Dependabot alerts in the browser engine. All 20 code-scanning findings fixed:
  session ids, transcript paths, account ids, project folders and WireGuard files are validated before use, the OpenCode reader
  passes its arguments on stdin, route names must be known routes, and the CI token is read-only. A WireGuard import must now end in `.conf`.
- **Wayland**: xerm uses its built-in browser on Wayland (Chromium only embeds on X11), so agents' browser tools are answered instead
  of failing with "the xerm window is not open". `xerm doctor` says whether you run X11 or Wayland. A headless-Weston check runs in CI.
- **Install**: Electron is fetched by `electron/get-electron.py`, checked against the official release checksum, with no Node or npm
  needed (Electron 41+ needs Node 22 to install through npm, and Ubuntu 24.04 ships Node 18). `python3-gi-cairo` is now a declared dependency.
- **Docs**: a new site (overview, install, guide, glossary) with a real demo recording, a reworked README, roadmap, code of conduct,
  a guide to adding your own agent, and a reproducible demo recorder (`scripts/demo/`).
- **Repo**: Dependabot alerts, security updates and version updates are on; Discussions and private vulnerability reporting are on.

## 0.1.0

First public version.

- **Daemon and CLI** (Go): tracks every agent, approvals with rails and an append-only log, tasks with queue and schedules, hours,
  usage per account, MCP tools, phone page over Tailscale, systemd service.
- **Window** (GTK): Board with status filters and next-step actions, Agent session with terminal, Files, Changes, Plan and Details,
  Prompts, interrupt and clipboard tools; Tasks and Notes; Hours with export; Conversations with Markdown export; Map; Tools;
  Documents (multi-folder workspace, Go to File, Search in Files, replace, split view, Go to Symbol, hidden files); Settings
  as fixed panes; Glance; light, dark and high-contrast themes that follow the desktop.
- **Browser**: Chromium (Electron) hosted inside the window with profiles, tabs (groups, pinned, audio), history, bookmarks,
  extensions, Chrome login import, VPN, ad blocking and agent control; WebKit browser as fallback.
