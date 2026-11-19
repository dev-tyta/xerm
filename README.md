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

The daemon idles at about 15 MB and is restarted by systemd if it ever dies. Closing the window or logging
out never touches it.

## Install

See [INSTALL.md](INSTALL.md). Short version: `./scripts/package.sh`, unpack the tarball, run `./install.sh`,
then `xerm doctor`.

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
