# xerm — features addendum (proposal, not yet approved)

Extends `2026-11-19-xerm-design.md`. Nothing here is built. Mockups for the three new screens are in `mockups/index.html` (#conv, #map, #usage).

## 1. What `tawn` does (source: `~/Documents/GitHub/tawn-hq`, CLI `~/.local/bin/tawn`)

tawn ("the twin you own") is a local-first personal AI memory: you `note` things, it `compile`s them into searchable chunks plus a wiki, `enrich`es chunks with titles, summaries, entities and relations, and `recall`s them; it routes questions to local or cloud models; it exposes an MCP server. The parts that overlap with xerm:

| tawn feature | What it does | xerm feature it suggests |
|---|---|---|
| `ledger` / `reconcile` | "Sovereignty ledger": where tokens went and what it cost | Usage page: tokens and estimated cost per agent/project/day |
| `observe` | Ambient observer: what you and your agents worked on | Daily digest / activity journal built from sessions |
| `federation` | Registered source paths watched; AI-tool sessions auto-ingested | Agent sources registry (Claude, Codex, Gemini, drop-in folders) with a status per source |
| `skill` | Reusable instructions, portable to every agent | Skill library view with where each skill is installed and used |
| `grant` | Capability grants, deny-all by default, integrity-checked | Grants view, and deny-by-default policy for "approve all" |
| `doctor` | Health checks | `xerm doctor` (service, socket, tmux, transcripts readable, WakaTime key, limits tap) |
| `mcp` | tawn's own MCP server | An xerm MCP server so agents can ask "what are my tasks", claim one, and report progress |
| `enrich` entities/relations, `wiki` | Knowledge graph from notes | A graph source for the Map screen when tawn is installed (read-only) |
| `export` JSONL/markdown | Portable bundles | Export for tasks, hours, conversations |

Integration stance (my call): xerm works without tawn. When tawn is present, xerm may read its wiki/graph and ledger read-only. xerm never writes into `~/.tawn`.

## 2. Session limits and handoff (new requirement)

Facts found on this machine:
- Transcripts record a limit only after it is hit: a `quotaLimits` field with `status: rejected`, `rateLimitType: five_hour` and an exact `resetsAt` epoch. That gives the reset time but no warning.
- Claude Code's status-line command receives live JSON on stdin that documents `rate_limits.five_hour.used_percentage` and `.resets_at` (and the same for `seven_day`), `context_window.used_percentage`, `cost.total_cost_usd`, `session_id`, `transcript_path` ([docs](https://code.claude.com/docs/en/statusline)). That is the early-warning source. Not yet verified on this machine's version.

Design:
- A tiny status-line "tap" script (chained in front of the existing caveman status line, which keeps working) writes each session's latest JSON to `~/.local/share/xerm/live/<session_id>.json`. It adds near-zero cost and no network. It needs one edit to `~/.claude/settings.json` (backed up first); this needs the user's consent.
- xermd computes burn rate (percent per hour) and time-to-limit per window and per agent, and shows who is using it.
- Thresholds (editable): at 80% of a window, prepare a handoff for every busy agent and notify; at 90% or under 30 minutes to the limit, offer to pause new tasks and queue a resume at the reset time (user approves).
- Handoff document: built instantly from what xerm already knows (plan state, last action, files changed, decisions and open questions from the last messages, exact resume command), written to `HANDOFF.md` in the project only on the user's click or when they enable auto-save. An optional richer version asks the agent itself to write it (costs usage, so opt-in).
- Resume: a queued task "continue from HANDOFF.md" scheduled at `resets_at`, still subject to the queue-and-approve policy.

## 3. Conversations view

A Conversations screen lists every session across agents (title, project, agent, duration, outcome, tokens) and shows the thread as turns: what you asked, a one-line summary of what the agent did, and grouped tool activity ("read 3 files, ran 4 commands, used skill X"), with a "What it did" side panel: files changed with line counts, method (skills, MCP, sub-agents, mode), open questions, cost. Summaries are heuristic from the records (no model call). "Summarize with Claude" is opt-in and costs usage. Full-text search across conversations. Reads only the first and last parts of huge transcripts and indexes incrementally.

## 4. Map view (Obsidian-style graph of files)

What Obsidian does: notes are nodes, `[[wikilinks]]` are edges, a global graph and a local graph (neighbors of the open note, adjustable depth), filters and color groups, backlinks panel. What graphify does ([guide](https://emelia.io/hub/knowledge-graph-graphify-guide), unverified details): parses code with tree-sitter into a graph, detects communities, names "god nodes" (most connected), writes `graph.json` plus an interactive `graph.html` and can export an Obsidian vault.

xerm Map (v1 scope, my call):
- Nodes: files in the registered projects (markdown, code), plus notes folders.
- Edges: markdown links and wikilinks; imports for Python, JS/TS and Go found with fast pattern-based parsing (tree-sitter is a later upgrade because it adds weight); "edited together" links from agent sessions (files changed in the same turn).
- Views: whole map and local graph; filters (type, project, age, touched by an agent); color by area, last agent or age; node size by connections; recently-agent-edited files glow; backlinks panel; open in Sublime; "ask an agent about this file".
- Rendering: layout computed in the Go service (capped at about 2,000 nodes, cached, recomputed on change), drawn with Cairo in the window. If graphify's `graph.json` or tawn's wiki graph exists in a project, xerm can load it as an extra layer.
- Honest limit: it is a map for orientation, not a full code-intelligence tool; the first version will be rougher than Obsidian on very large repos.

## 5. WakaTime

Facts found: `wakatime-cli` v2.28.4 on this machine already parses Claude Code transcripts (its log shows `ai/claude.go` reading `~/.claude/projects/*.jsonl`), and the Sublime WakaTime plugin sends editor heartbeats. Pushing the same Claude time again would double count.

Proposal (my call, user can change):
- Read: pull today/week totals from the WakaTime API (key from `~/.wakatime.cfg`) into the Hours screen next to xerm's own numbers, so the two can be compared.
- Push: send heartbeats only for time WakaTime cannot see: non-Claude agents, manual timers, and task time, categorized as AI coding, with the project name and duration only (no file contents). Off by default; the user turns it on.
- Never sends prompts, code or paths beyond what WakaTime already receives.

## 6. Further features proposed (ranked by value for cost)

1. Approval log and approve-all rails (already in design).
2. `xerm doctor` and one-line install check.
3. Daily and weekly reports (what each agent did, hours, tokens), exportable.
4. Token and cost per session and per project (token counts first; cost from a price table the user edits).
5. Context meter per agent with a warning near full, and a "compact or hand off" suggestion.
6. xerm MCP server so agents can read their assigned task and report progress.
7. Per-agent resource view (RAM/CPU of its process tree) with pause and resume.
8. Task templates and dependencies; recurring tasks ("nightly cleanup").
9. Session replay timeline and bookmarks inside a conversation.
10. Quiet hours, do-not-disturb, per-project notification rules.
11. Tag and filter everything (project, label, agent).
12. Export and backup of xerm's own data; schema versioning.
13. Pluggable agent adapters (Claude today; Codex/Gemini via drop-in format, then native readers).
14. Optional team layer later (shared task list, read-only status sharing) with the data format already compatible.

Deliberately not proposed: telemetry, cloud sync, auto-approving anything beyond the user's rails, running agents without approval.

## 7. Open decisions for the user

1. OK to add the status-line tap to `~/.claude/settings.json` (with backup) for the usage warning?
2. WakaTime: pull totals plus push only what WakaTime can't see (recommended), or pull-only, or push everything?
3. Map v1: pattern-based links now, tree-sitter later (recommended), or tree-sitter from the start?
4. tawn: read-only integration only when installed (recommended), or ignore it?
