# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

(Design-language note: the shipped app is a native Linux desktop app, not a website. The platform value above only selects the HTML mockup tooling; there is no iOS/Android/web design language to follow. See Stack.)

## Stack

Confirmed by the user: Linux first (macOS/Windows later); a small Go background service (status, tasks, working hours, storage) plus a native GTK window that embeds a real terminal (VTE) for the Claude Code CLI; very low RAM is a hard goal; package as a tar.gz (sudo is available for installing dependencies). The window only exists while open; the Go service is the always-on part.

## Users

Primary: one developer on a modest laptop (2 cores, ~8 GB RAM) who runs several AI coding agents (Claude Code first, other CLIs later) across many projects at once and needs to see, steer and correct them without opening a browser. Secondary (later): small teams. The first version is solo, with data formats kept ready for sharing.

## Product Purpose

xerm is a lightweight command center for AI coding agents. It shows every agent and what it is doing right now, including which skills, MCP servers and working approach (permission mode, plan progress, process skills) it is using; lets you give corrections inside an embedded Claude Code terminal; lets you draft tasks, queue them, and assign changes to an agent; and tracks working hours. Success: glanceable in under two seconds, costs far less RAM than a browser tab, and never starts expensive work without the user's say-so.

## Positioning

Browser-based agent dashboards and Electron apps cost hundreds of MB and a browser. xerm is a small Go service plus a native window that reads the agents' own session records (no instrumentation of the agent), so it works with Claude Code today and any CLI agent later through a simple drop-in format.

## Operating Context

Runs beside Sublime Text and a tmux-backed terminal workflow on Linux Mint (Cinnamon). Agents live in tmux sessions so they survive closing the window. Heavy commands should run capped (the `lite` wrapper). The user is often on battery with a tight RAM budget. Data comes from `~/.claude/projects/*/*.jsonl` transcripts and `~/.agent-tracker/*.json` drop-ins.

## Capabilities and Constraints

- Agent board: status (working / needs you / done / idle), current action, plan progress, last message.
- Agent internals: skills used, MCP servers/tools used, sub-agents, permission mode, hooks fired, context size.
- Embedded Claude Code terminal per agent (attach to its tmux session) for direct corrections.
- Tasks: draft, queue, assign to an agent; default behavior is Queue, then ask before starting (confirmed).
- Working hours: per project and task, from agent activity plus manual timer; weekly view.
- Constraints: Linux only for now; Go for the service; GTK + VTE for the window; no browser; idle service target well under 20 MB; window target under 100 MB; no network calls by default; read-only access to agent transcripts.
- Replaces the Sublime Text agent dashboard (confirmed by the user): the in-editor dashboard (`Ctrl+Alt+D`, status-bar summary, click-to-open) becomes a thin client of xerm. Sublime must open or focus the xerm window, show its summary in the status bar, and keep "send file/selection to agent" working. xerm must therefore be reliable, fast to open (focus an existing window instantly) and never regress what the Sublime dashboard does today.
- Undecided: team sharing model; remote agents; which non-Claude agents to support first.

## Brand Commitments

Name: **xerm** (confirmed by the user, written lowercase).

## Evidence on Hand

Existing prototype in `~/.config/sublime-text/tools/`: `claude_tracker.py` (transcript parsing, status, plan, activity), `agentd.py` (always-on service, notifications), `sysmon.py` (RAM/CPU culprit), `dashboard.html` (browser view with board / timeline / projects). Measured: a warm tracker scan takes ~14 ms; the Python service uses ~47 MB. No real users, testimonials or benchmarks beyond these local measurements.

## Product Principles

1. Glance first: the answer to "does anything need me?" is visible without clicking.
2. Never start costly work without consent: queue by default, caps on memory and CPU.
3. Show the agent's real working method (skills, MCP, mode, plan) from its own records, not guesses.
4. Be light enough to leave open all day.
5. Corrections happen in place: one click from a status to the terminal that can fix it.

## Accessibility & Inclusion

Keyboard-complete; status never conveyed by color alone (glyph plus label); respects reduced motion; readable at 1080p on a 13-inch laptop.
