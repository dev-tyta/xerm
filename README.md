# xerm

[![CI](https://github.com/dev-tyta/xerm/actions/workflows/ci.yml/badge.svg)](https://github.com/dev-tyta/xerm/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A native Linux command center for AI coding agents (Claude Code first). One small Go service that never
stops, and a GTK window you open when you want to look. It shows every agent, what it is doing, whether it
needs you, what it is allowed to do, how long it worked, and what your toolchain costs, without a browser.

- **Board**: every agent grouped by status, most recently worked-on first. Approve a waiting prompt, or all
  waiting prompts at once (destructive ones always need their own click).
- **Agent**: a live strip (context, cost, memory), the real terminal (VTE) attached to the agent's tmux pane,
  resume under any account, a correction box.
- **Tasks**: draft, queue, approve and recurring work. Nothing starts without your approval unless you set a
  working-hours window.
- **Hours**: agent time and your hands-on time per day and project, optional WakaTime.
- **Conversations**: search every recent transcript, read a thread.
- **Map**: a file graph of the project (symbols, imports, impact), also offered to agents over MCP.
- **Accounts**: several Claude logins, usage limit per account, switch by hand for the next session.
- **Tools**: MCP servers (memory), hooks (time and failures), skills (use). Read-only.
- **Reports**: `xerm report` writes the day or week as Markdown.
- **Browser**: Chromium (Electron) hosted inside the window on X11, with the built-in WebKit browser as the fallback. Every xerm
  profile (and Private), tab strip with pinned tabs, groups, audio mute and drag to reorder, history, bookmarks,
  find, downloads, a New Tab page, Chrome extensions (install from the Web Store or import from Chrome), your Chrome logins
  imported per profile, VPN per profile, ad blocking, and its own Settings page. Agents drive it over MCP (`browser_*` tools:
  read, click, type, console, screenshot) with an in-browser permission card (Allow Once / Always / Never) and a Pause button.
  Google refuses sign-in inside embedded browsers; use the imported Chrome logins or Chrome itself for that.
  See [docs/BROWSER.md](docs/BROWSER.md).
- **Documents**: read and edit files in xerm: code and text with syntax colours, Markdown, HTML and SVG with a live
  preview, images with zoom, pdf, Word, Excel, PowerPoint and OpenDocument as pages (edit those in LibreOffice).
  Unsaved work is guarded, files changed on disk are noticed. xerm also appears in the file manager's "Open with"
  and, in Nemo, a right-click "Open in xerm".
- **Phone**: `xerm phone on` pings your phone through KDE Connect when an agent needs you. `xerm phone web on` serves a
  small page (board, per-agent view, slide-to-approve, prompts after a confirm tap, tasks, notes) on loopback and your
  Tailscale address only; `xerm phone pair` gives a one-time code, `xerm phone https on` adds a real https address through
  Tailscale. Every action is logged to `phone-audit.jsonl`.
- **Capture**: screenshots and screen recordings (with your voice and the computer's sound if you want) from the status bar,
  saved to `~/Pictures/xerm-captures/` and sendable to an agent. Agents get `capture_*` tools after you allow them, and the
  `/xerm-demo` skill films a real demo and edits it with Hyperframes.
- **Logins**: every Claude login shares skills, plugins, agents, settings and history with the default one (logins stay separate);
  Accounts live in Settings. **Glance** is a small always-on-top window of who needs you.
- **VPN**: choose where the browser's traffic comes out: Tor with an exit country (needs `tor`), or WireGuard files
  and NordVPN locations through `wireproxy` (`scripts/get-wireproxy.sh`). A profile set to use it loads nothing
  while it is down.
- **Everywhere**: command palette (`Ctrl+Shift+P`), network speed readout and test, whole-window themes, dev servers
  on the Board, `xerm-preview FILE` to view a file in an xerm tab, links open in the xerm browser.

The daemon idles at about 15 MB and is restarted by systemd if it ever dies. Closing the window or logging
out never touches it.

## Install

See [INSTALL.md](INSTALL.md). Short version: unpack `xerm-v*-linux-amd64.tar.gz`, run `./install.sh`,
then `xerm doctor`. To build it yourself: `./scripts/package.sh`. To make xerm your web browser:
`xdg-settings set default-web-browser xerm-browser.desktop` (or
`xdg-mime default xerm-browser.desktop x-scheme-handler/https`).

### Platforms

| Platform | State |
| --- | --- |
| Debian, Ubuntu, Mint (amd64, arm64) | `.deb` and tarball |
| Other Linux with systemd, GTK3, tmux | tarball + `install.sh` (install the packages by hand) |
| macOS, Windows | not supported: xerm leans on systemd, tmux panes, GTK3/VTE and X11 embedding |

### Requirements

Linux with X11 (Cinnamon, GNOME, KDE or similar; the Chromium browser is hosted inside the window through X11, and falls back to
its own window elsewhere), `tmux`, Python 3 with GTK 3, VTE and GtkSource bindings, and Claude Code. WebKitGTK is needed for the
built-in browser and previews. Node 18+ and the network are needed once, to fetch Electron for the Chromium browser.

## Replace the old Sublime dashboard

See [docs/CUTOVER.md](docs/CUTOVER.md): `xerm cutover --check`, `--apply`, `--rollback`.

## Commands

Run `xerm` with no arguments for the list. Notable ones: `xerm status`, `xerm focus`, `xerm task`,
`xerm hours`, `xerm report`, `xerm claude` and `xerm shell-init` (make every terminal `claude` linkable),
`xerm mcp` (graph and task tools for agents), `xerm waka login`.

## Develop

Go 1.27, standard library only, `CGO_ENABLED=0`; the window is Python 3 with GTK 3 and VTE.

```
go vet ./... && go test -race ./...
python3 -B -m unittest discover -s tests/ui
scripts/test-window.sh scripts/test-tasks.sh scripts/test-install.sh   # acceptance, under Xvfb
```

Design: `docs/superpowers/specs/`. Plans: `docs/superpowers/plans/`.

## Project layout

| Path | What lives there |
| --- | --- |
| `cmd/xerm`, `internal/` | The Go daemon, CLI and MCP server (standard library only) |
| `lib/xerm_ui/` | The GTK window: pages, logic modules (unit-tested without GTK) and the shared `ui_kit` |
| `electron/` | The Chromium browser (Electron), driven by the daemon and hosted inside the window |
| `lib/cinnamon`, `lib/sublime` | Panel applets and the older Sublime dashboard |
| `internal/phoneweb` | The phone page (served over your tailnet) |
| `tests/ui`, `tests/e2e`, `scripts/test-*.sh` | Unit tests, headless GTK checks and the acceptance run |
| `docs/` | Browser design, the redesign plan, cutover notes, logo kit |

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately, as described in
[SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Testimony Adekoya.
