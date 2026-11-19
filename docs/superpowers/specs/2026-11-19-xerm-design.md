# xerm — design

Status: draft for approval · Date: 2026-11-19 · Owner: Testimony (solo, team-ready later)

## 1. Intent and why

xerm is a native Linux app that lets one developer see, steer and plan all the AI coding agents running on their machine without opening a browser. It replaces the Sublime Text agent dashboard and the Chrome-tab dashboard that exist today.

Why: today the picture of "what are my agents doing, do any need me, what are they allowed to do" lives in three places (a Sublime tab, a browser page, terminal panes), and the browser version costs far more memory than the information is worth on a 2-core, 7.8 GB laptop that already froze under memory pressure. The user also wants to give corrections to an agent from the same place, queue and draft work for agents, and see working hours.

Success looks like: glance at xerm and know in two seconds whether anything needs you; one click from a status to the terminal that can fix it; xerm itself idles around 15 MB and its window stays under ~100 MB; nothing expensive starts without approval.

## 2. Goals, non-goals, anti-goals

Goals
- Live board of all agents with status, current action, plan progress, and the agent's real method: permission mode, skills used, MCP servers/tools used, sub-agents, hooks, context size.
- Embedded Claude Code terminal per agent, plus a correction box.
- Tasks: draft, queue, assign to an agent, approve to start (default: queue, ask before starting).
- Working hours: agent time and hands-on time, per project and task, against configurable working hours.
- Toolbox view: MCP health, skill usage, hook cost, plugin memory cost.
- Fully replace the Sublime Text agent dashboard (status bar, Ctrl+Alt+D, click-to-open, notifications, send-to-agent).
- Linux first; installable from a tar.gz on any x86_64 Linux with GTK 3 and VTE.

Non-goals (now)
- macOS and Windows; remote or cloud agents; team sharing and accounts; editing agent transcripts; replacing Claude Code's own interface.

Anti-goals (would make it a failure even if it works)
- Becoming heavy: idle service above ~20 MB or a window above ~100 MB.
- Starting an agent or any costly command without the user approving it.
- Sending any data off the machine.
- A dashboard that must be open to be useful: the service and notifications must work with the window closed.

## 3. Constraints

- Hardware: 2 cores, 7.8 GB RAM, often on battery; memory pressure freezes have happened. Agent panes run under memory-capped cgroups (existing) and heavy commands go through `lite` (existing).
- Linux Mint (Cinnamon, X11), Python 3.12, GTK 3 + VTE 2.91 + python3-gi present; GTK 4/VTE-4/WebKit-6 are not installed and are not needed. Go and Rust are not installed; sudo is available. gcc is present.
- Read-only access to agent transcripts (`~/.claude/projects/*/*.jsonl`, up to 200+ MB each; the parser must tail-read, never load whole files). Drop-in JSON from other agents in `~/.agent-tracker/*.json`.
- Agents live in tmux sessions named `sub-<agent>-<project>-<n>` so they outlive any window.

## 4. Approaches considered

A. Python service + Python GTK window. Fastest to build, reuses existing tracker. Rejected as the end state: the always-on Python service costs ~47 MB.
B. Go background service (`xermd`) + Python GTK window (`xerm-ui`). Chosen by the user. Always-on part ~10–15 MB; the window exists only while open; a clean socket boundary lets either side change.
C. All Go with GTK bindings. Rejected: terminal-widget bindings (VTE) are immature, it needs dev packages and CGO, and it slows iteration.
D. Tauri/Electron/Chrome app window. Rejected: hundreds of MB, and the user explicitly does not want Chrome.

## 5. Decisions made with the user

- Name: **xerm**.
- Linux now, other platforms later; Go where speed or memory matters.
- Approach B.
- Solo first; keep data formats team-ready.
- Assigning a task queues it; the user approves before it starts.
- xerm takes over the Sublime Text agent dashboard.
- Package as `tar.gz`; use sudo to install dependencies.

## 6. Architecture

```
agent transcripts ─┐                       ┌─ xerm-ui (GTK3 + VTE, only while open)
~/.agent-tracker ──┼─► xermd (Go) ──socket─┼─ xerm CLI (status, tasks, hours, focus)
tmux sessions ─────┘   │  scanner            └─ Sublime plugin (status bar, Ctrl+Alt+D)
                       │  tasks, hours store
                       │  launcher (tmux + cgroup scope)
                       └─ notifications (notify-send)
```

xermd (Go, single static binary, systemd user service)
- Scanner: incremental tail-read of JSONL (head 256 KB for metadata, then last N MB for huge files; resume at byte offset). Extracts: status, cwd, branch, title, prompt, last text, pending tool, plan (TaskCreate/Update/TodoWrite), tool counts, activity per 10 min, **skills** (`Skill` tool_use), **MCP calls** (`mcp__server__tool`), **sub-agents** (`Task`/`Agent`), **permission mode** (`permission-mode` records), **hooks** (hook attachments), **model/usage** (assistant `message.model`, `usage`).
- Resource view: per-agent process tree RSS/CPU from `/proc` (reuse sysmon's grouping), pause/resume via SIGSTOP/SIGCONT, stop via tmux.
- Tasks and hours store: append-only JSONL plus a small snapshot, under `~/.local/share/xerm/`. No database (call: keeps RAM and install size minimal; revisit if querying gets slow).
- Launcher: creates the tmux session, wraps in `systemd-run --user --scope` caps, applies the task's permission mode/skill/memory cap. Never starts without approval (policy in settings: ask / now / within working hours).
- Hours: agent time from transcript activity gaps; hands-on time from X11 idle (XScreenSaver extension, optional, off if unavailable); working-hours windows and timezone; optional WakaTime read.
- IPC: Unix socket `$XDG_RUNTIME_DIR/xerm.sock`, newline-delimited JSON requests plus a `subscribe` stream. Idle target ≤ 15 MB RSS.
- Notifications: needs-you, finished, over-budget; quiet outside working hours.

xerm-ui (Python 3 + GTK 3 + VTE, started on demand)
- Native widgets and Cairo for charts; no web view. Visuals follow `mockups/index.html` (6 screens).
- Terminal: VTE running `tmux attach -t <session>` for the selected agent; correction box sends via `tmux send-keys` ("send now") or queues to the next turn.
- A second launch focuses the existing window (single instance); `xerm focus` from Sublime must feel instant.

xerm CLI (same Go binary): `xerm status [--short]`, `xerm focus [agent]`, `xerm task add|list|approve`, `xerm hours [--week]`, `xerm doctor`.

## 7. Features (full outline)

Board: status groups (needs you / working / finished / idle), what the agent is doing now, why it is waiting, plan progress, method chips, last move, approve-all.
Agent view: Method (approach, process skill, model, context %, memory cap), skills used, MCP servers and failures, sub-agents and hooks (runs, slowest); Plan; Files changed with diff; Activity timeline; terminal; correction box; pause, stop, copy resume command; open in Sublime.
Tasks: draft, queue, running, done; assign to project and agent; permission mode, memory cap, required first skill, acceptance checks ("done when"), schedule (ask / now / within hours); templates; dependencies between tasks; approve queued in one action; honest capacity line (how many agents fit in memory).
Hours: week stacked by project, today timeline with working-hours band, agent vs hands-on time, outside-hours total, edit hours/timezone, export week (Markdown/CSV), optional WakaTime.
Projects: git branch and dirty state, agents and hours per project, new agent here, open in Sublime.
Toolbox: MCP servers with health and idle memory cost, skills used and always-on, hooks by cost (flags slow or memory-heavy hooks), enable/disable plugins.
Search and palette (Ctrl+K): agents, tasks, files, skills, full-text over recent transcripts.
Extras for a solid tool: daily/weekly report text ("what each agent did"); handoff-summary helper and a warning when a session transcript passes ~50 MB; per-session token/cost estimate from `usage`; session replay timeline; quiet mode; keyboard-complete navigation; Sublime and tmux integration.

## 8. Sublime Text takeover

The in-editor dashboard (`claude_dashboard.py`: phantoms, spinner, web command) is retired. A thin `xerm_client.py` replaces it:
- Status bar: subscribe to `xermd`, show `Agents ▶n ⚠n ✔n` (same text as today).
- `Ctrl+Alt+D` and the Claude menu entries run `xerm focus` (launches if absent).
- Click-to-open from xerm opens or focuses the matching Sublime project via `subl`.
- `workspace.py` keeps launching/attaching agent panes and `Send file/selection to agent`; its drop-in heartbeat writes stay.
- `agentd.py`, `claude_tracker.py` and `dashboard.html` remain until a parity checklist passes (status bar, spinner, notifications, click-to-open, memory use), then are removed. The browser view is not carried forward (optional later behind a flag).

## 9. Packaging and install

`scripts/package.sh` builds `xerm-<version>-linux-<arch>.tar.gz` (+ SHA256): `bin/xermd`, `bin/xerm`, `lib/xerm_ui/`, `share/applications/xerm.desktop`, icon, `share/systemd/user/xermd.service`, Sublime plugin, `install.sh`, `uninstall.sh`. `install.sh` checks for python3-gi, GTK 3, VTE and tmux, prints the exact `sudo apt install …` line if something is missing (or runs it with `--apt`), installs to `~/.local` (or `/opt/xerm` with `--system`), enables the user service, never touches agent data. The Go toolchain is installed to `~/.local/go` from the official tarball for building (no sudo). `.deb` and other architectures (GOARCH=arm64) follow; macOS/Windows later.

## 10. Phases

0. `xermd` reaches parity with `agentd` + `sysmon` (scan, status, notifications, resource culprit) with golden-file tests built from real, redacted transcripts; `xerm status`.
1. Window: Board + Agent view + terminal + correction box.
2. Tasks (queue, approval, launcher with caps).
3. Hours (store, timeline, working hours, export).
4. Toolbox and search/palette.
5. Sublime cutover, parity checklist, retire old pieces; tar.gz + installer; install test on a clean user account.
6. Reports, handoff helper, token/cost, polish; start the Chrome/other-RAM reductions the user plans.

## 11. Verification

- Parser: golden tests on transcript fixtures, including a >200 MB synthetic file (must stay tail-read, <2 s cold).
- Memory: `scripts/measure.sh` records xermd idle RSS and window RSS; budgets above fail the check.
- Behavior: Sublime parity checklist run by hand; screenshots of each screen compared with the mockups.
- Install: tarball installed on a fresh user account and on a machine without Go.

## 12. Left to the builder

Go package layout; JSON-RPC message shapes; exact diff rendering in the Files tab; icon and desktop-file details; how to detect hands-on time on X11 without extra packages (fall back to "agent time only" if unavailable); schema versioning of the task and hours files.

## 13. Calls I made (not agreed with the user)

- Plain JSONL + snapshot storage instead of SQLite.
- Unix-socket JSON protocol rather than D-Bus or HTTP.
- Window in Python (GTK 3 + VTE) because GTK 4/VTE-4 are not installed and a pure-Go terminal widget is immature.
- Dark theme, single accent, no blur in the window itself (cheap to render).
- Retire the browser dashboard rather than carry it forward.
