# xerm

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
- **Toolbox**: MCP servers (memory), hooks (time and failures), skills (use). Read-only.
- **Reports**: `xerm report` writes the day or week as Markdown.
- **Browser**: a WebKit browser inside the window. Vertical tabs with groups, one profile per Chrome identity
  (import history, bookmarks, sessions and saved logins), find, zoom, downloads, reader view, ad blocking, themes,
  a new tab page, an error page that says what failed, right-click menus, calls (Meet, Zoom, Teams) run in Chrome
  inside a tab. Agents drive it over MCP (`browser_*` tools: read, click, type, console, audit, responsive, network)
  and you see every step, with an avatar per agent, a live picture of its tab, and Pause. Each agent is asked once
  (Always / Never allow). See [docs/BROWSER.md](docs/BROWSER.md) and [docs/BROWSER-PLAN.md](docs/BROWSER-PLAN.md).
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

The macOS-like desktop that xerm is developed on is a separate export,
`xerm-desktop-*.tar.gz` (`./install.sh` inside it). It is optional and safe to skip.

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
