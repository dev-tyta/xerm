# xerm

[![CI](https://github.com/dev-tyta/xerm/actions/workflows/ci.yml/badge.svg)](https://github.com/dev-tyta/xerm/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/dev-tyta/xerm)](https://github.com/dev-tyta/xerm/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-informational)

**See which AI coding agent needs you.**

xerm is a dashboard for AI coding agents on Linux. When you run several agents at once (Claude Code today), each one stops now and then to ask permission, and a waiting agent looks exactly like a working one. xerm lists every agent, tells you which is waiting, shows what it is asking, and lets you answer in one click.

![xerm approving a waiting agent, then showing tasks and hours](docs/media/demo.gif)

*The real window with made-up projects. [Watch the 30-second video](docs/media/demo.mp4) or read the [site](https://dev-tyta.github.io/xerm/).*

## Why

- **One Board instead of five terminals.** Every agent by status: needs you, working, finished, idle.
- **Safe approvals.** Ordinary prompts can be approved in a click. Destructive ones (deleting files, force pushes) always show the command and need a second, deliberate click. Nothing is approved for you.
- **Always on, tiny.** A small background service (about 15 MB) watches your agents and restarts itself if it dies. The window is separate: closing it never touches your agents.
- **Local.** It reads the session files your agents already write. No network calls by default, no telemetry, no changes inside the agents.

## Install

Debian, Ubuntu, Mint:

```bash
sudo apt install ./xerm_0.1.1_amd64.deb     # from the latest release
systemctl --user enable --now xerm.service
xerm doctor
xerm shell-init install                       # then open a new terminal and run claude as usual
```

Other Linux: unpack the tarball from the [releases](https://github.com/dev-tyta/xerm/releases/latest) and run `./install.sh`. Details, requirements and uninstall: [INSTALL.md](INSTALL.md).

xerm needs Linux with X11 (Cinnamon, GNOME, KDE or similar), `tmux`, Python 3 with GTK 3, and Claude Code. macOS and Windows are not supported.

## What is inside

| Page | What it does |
| --- | --- |
| **Board** | Every agent by status. Approve a waiting prompt. |
| **Agent** | Its real terminal, plus context, cost and memory. |
| **Tasks** | Draft, queue and schedule work. Nothing starts without your approval. |
| **Hours** | Agent time and your hands-on time, per day and project. |
| **Conversations** | Search every recent transcript. |
| **Map** | A graph of a project's files, also offered to agents over MCP. |
| **Documents** | Read and edit code, Markdown, PDF and Office files. |
| **Browser** | Chromium inside the window. Agents can drive it, each time with your permission. |
| **Accounts** | Several Claude logins with their usage limits. You switch by hand. |

Also: a phone page to approve from your phone (over Tailscale), screenshots and screen recording, a command palette (`Ctrl+Shift+P`), and `xerm report` for a daily or weekly summary. The [guide](https://dev-tyta.github.io/xerm/guide.html) covers each page.

## How it works

```
 your agents (Claude Code in tmux)        xerm service (always on, ~15 MB)        xerm window (open when you look)
  write session files as they work  ──▶  reads them read-only, keeps live status ──▶  Board, terminal, tasks, hours
```

Any tool can show up on the Board by writing one small JSON file. See [docs/ADD-AN-AGENT.md](docs/ADD-AN-AGENT.md).

## Honest status

xerm is young (v0.1). It is used daily by its author, and these limits are known:

- The window uses about 120 MB when freshly opened and grows as you use pages. Our target is under 100 MB.
- The Chromium browser is embedded through X11. On Wayland xerm uses its built-in WebKit browser instead (agents can use it the same way). `xerm doctor` says which display you have.
- Claude Code is the only agent with full support. Others work through drop-in files, with fewer details.
- The `.deb` was tested on a fresh Ubuntu 24.04 container for dependencies, not yet on every distro.

See the [roadmap](ROADMAP.md) and the open issues.

## Contributing

Contributions of every size are welcome, in Go, Python, JavaScript, shell, docs and design. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the issues labelled `good first issue`. Report security problems privately: [SECURITY.md](SECURITY.md). Please follow the [code of conduct](CODE_OF_CONDUCT.md).

```bash
go vet ./... && go test -race ./...           # daemon, CLI, MCP server (Go, standard library only)
python3 -B -m unittest discover -s tests/ui   # window logic (Python 3, GTK)
(cd electron && npm ci && npm test)           # browser (Node 22)
scripts/demo/record.sh                         # re-record the demo with made-up agents
```

## License

[MIT](LICENSE) © 2026 Testimony Adekoya
