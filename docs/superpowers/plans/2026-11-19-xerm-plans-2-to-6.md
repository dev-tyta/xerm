# xerm Plans 2 to 6

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline, TDD, ledger at `.superpowers/sdd/<plan>/progress.md`). Execute one plan at a time, in order. Each plan ends with working, installable software and its own final review.

**Spec:** `docs/superpowers/specs/2026-11-19-xerm-design.md`, `...-features-addendum.md`; visuals in `mockups/index.html`. **Builds on:** Plan 1 (`docs/superpowers/plans/2026-11-19-xerm-core-service.md`, done): Go binary `xerm` with daemon, socket protocol (`internal/ipc`: `status`, `subscribe`, `ping`; `Reply{ts,counts,sessions[View],sys,usage}`), `internal/{session,transcript,store,dropin,sysmon,notify,usage,handoff,daemon}`, `cmd/xerm`, `scripts/{package,install,uninstall,measure,test-install}.sh`, `lib/sublime/xerm_client.py`.

## Global Constraints (all plans)

- Daemon idle RSS ≤ 15 MB; window ≤ 100 MB while open; no network except the explicit WakaTime calls in Plan 4; no telemetry.
- Window = Python 3.12 + GTK 3 + VTE 2.91 (python3-gi present; GTK4/WebKit not used). Go = standard library only, `CGO_ENABLED=0`.
- Agent control is gated: nothing starts, approves or edits Claude settings without the user's explicit action; approvals follow the rails in the design (parse the prompt first, destructive list needs individual confirm, append-only approval log, global off switch).
- Data under `~/.local/share/xerm/` (JSONL append-only + snapshots, versioned with a `v` field). Sockets/state: `$XDG_RUNTIME_DIR`.
- Tests: Go `go test -race ./...`; Python `python3 -B -m unittest discover tests`; each plan adds its own acceptance script under `scripts/`.
- Visual rules: dark, one accent (#6ea8ff), status = glyph + word (never colour alone), reduced-motion respected, Inter font if present else system sans.

## Review Focus (whole set)

1. An agent started outside xerm (no tmux): window shows it read-only, never errors.
2. Two agents in the same project: approvals, terminals and tasks must target the right one.
3. A pane whose text is not a recognisable permission prompt: never send keys.
4. `xerm focus` when the window is already open or the daemon is down.
5. Data files truncated mid-write or from a future schema version: load what is valid, never crash, never overwrite silently.

---

## Plan 2: Window (Board, Agent view, terminal, approvals)

**Goal:** `xerm-ui` GTK window matching the Board and Agent screens, with an attached terminal, correction box and gated approvals; `xerm focus`.

**Files:** create `lib/xerm_ui/{__init__,client,style,app,board,agent_view,terminal}.py`, `lib/xerm_ui/xerm-ui` (entry, executable), `share/applications/xerm.desktop`, `internal/panes/{panes.go,tmux.go}`, `internal/approve/{prompt.go,policy.go,log.go}`, `cmd/xerm/{focus.go,approve.go}`, tests alongside. Extend `ipc` with ops `capture`, `send`, `approve` (all return an error string rather than panic).

### Task 2.1: tmux pane registry and mapping
Produce `panes.Resolve(views []session.View) map[sid]Pane{Tmux string, PID int}` using: (a) registry `~/.local/share/xerm/panes.json` written by the launcher; (b) tmux `list-panes -a -F '#{session_name} #{pane_pid}'`, descendant `claude` process via `/proc/<pid>/task/*/children`, its `/proc/<pid>/cwd` and `--resume <id>` arg matched to the newest transcript; (c) otherwise unmanaged. Tests with a fake `/proc` and a fake tmux runner: `TestResolveByRegistry`, `TestResolveByProcessTree`, `TestUnmanagedWhenNoTmux`, `TestTwoAgentsSameProjectGetDistinctPanes` (Review Focus 2).

### Task 2.2: prompt parser and approval policy
`approve.Parse(paneText string) (Prompt{Command string; Options []string; YesKey string}, ok bool)`; recognises Claude Code's permission box (title line, command, numbered options) from fixtures in `testdata/prompts/*.txt` captured from real panes (redacted). `policy.Classify(cmd string) Class` returns `Destructive` for `rm -r`, `git push --force`, `git reset --hard`, `drop table`, `sudo`, writes outside the project; else `Normal`. Tests: `TestParseRealPromptFixtures`, `TestParseReturnsNotOKForPlainText` (Review Focus 3), `TestClassifyDestructive`, `TestApproveAllExcludesDestructive`.

### Task 2.3: approve op, log, off switch
`approve.Do(paneID, expectCmd string)` re-captures the pane, re-parses, verifies the command still equals `expectCmd`, then `tmux send-keys <YesKey>`; appends `{ts, agent, command, mode}` to `approvals.jsonl`; refuses when setting `approve_all=false` for bulk. Ops `capture` and `send` return pane text / send arbitrary text to a managed pane (correction box). Tests with a fake tmux: `TestApproveRechecksCommand`, `TestApproveRefusedWhenPromptChanged`, `TestApprovalLoggedAppendOnly`, `TestBulkDisabledBySetting`.

### Task 2.4: `xerm focus`
Go command: if the window's Gtk.Application is running (D-Bus name `dev.xerm.Window`) activate it, else exec `xerm-ui`; with `--agent <sid>` pass it along. Test: `TestFocusExecsUIWhenNotRunning` using an injectable runner.

### Task 2.5: window shell and Board
`app.py`: `Gtk.Application(application_id="dev.xerm.Window")`, single instance, dark CSS from `style.py` (tokens from the mockup), rail + header (xerm RSS and system line), `client.py` subscribes on a worker thread and marshals to the GTK loop with `GLib.idle_add`. `board.py`: grouped rows (Needs you / Working / Finished), status glyph + word, method chips, plan bar, keyboard navigation (Up/Down/Enter, 1-8 sections). Python tests with a fake Reply: `test_group_order`, `test_row_text_never_color_only`, `test_client_reconnects`.

### Task 2.6: Agent view and terminal
`agent_view.py`: left Method panel (approach, skills, MCP incl. failures, sub-agents, hooks, context %), right VTE terminal running `tmux attach -t <session>` for managed agents, read-only notice for unmanaged ones; correction box (Send now = `send` op; Queue for next turn = stored note); Approve button visible only when `capture` parses a prompt. Tests: `test_unmanaged_agent_is_read_only`, `test_approve_button_only_with_prompt`.

### Task 2.7: acceptance and Sublime hook
`scripts/test-window.sh` launches the UI against a fake daemon with `GDK_BACKEND=x11` + Xvfb if available (else skips with a message), checks it stays under 100 MB and exits cleanly; add `xerm-ui` and the desktop file to `package.sh`; update `lib/sublime/xerm_client.py` `Ctrl+Alt+D` binding to `xerm focus`.

---

## Plan 3: Tasks and launcher

**Goal:** draft, queue, approve and run tasks; launcher starts agents in tmux under memory caps; dependencies, templates, recurring tasks.

**Files:** `internal/tasks/{model,store,schedule,deps}.go`, `internal/launcher/{launcher,cgroup,tmuxsession}.go`, ops `task.list|task.add|task.update|task.approve|task.start|task.cancel`, `lib/xerm_ui/tasks.py`, `cmd/xerm/task.go`.

- **3.1 Task model and store:** `Task{ID,Title,Prompt,Project,Agent,Mode,MemMB,FirstSkill,DoneWhen,State,Schedule,DependsOn,CreatedAt}` with states `draft|queued|running|done|cancelled`; append-only `tasks.jsonl` + snapshot, `v:1`. Tests: round-trip, `TestLoadSkipsCorruptLines`, `TestFutureVersionLoadsReadOnly` (Review Focus 5).
- **3.2 Queue policy:** default `ask`; `within_hours` only starts inside working hours when the user enabled it; dependencies start only after the predecessor's session is `done`. Tests: `TestNothingStartsWithoutApproval`, `TestDependencyWaitsForDone`, `TestOutsideHoursWaits`, `TestCapacityLine` (agents that fit by free RAM).
- **3.3 Launcher:** build the command `systemd-run --user --scope -p MemoryHigh -p MemoryMax -p MemorySwapMax -- claude [--permission-mode M] "<prompt + done-when>"` inside `tmux new-session -d -s sub-<agent>-<project>-<n> -c <cwd> -e SUBLIME_AGENT=<agent> -e PONYTAIL_DEFAULT_MODE=<mode>`; register the pane. Tests with a fake runner: exact argv, `TestPromptIncludesDoneWhen`, `TestRefusesWhenBelowFreeRAMFloor`.
- **3.4 Recurring tasks and templates:** cron-like `every: 1d at 02:00`; templates are task files in `~/.local/share/xerm/templates/`. Tests for next-run computation incl. DST/timezone.
- **3.5 UI + CLI:** `tasks.py` per the Tasks mockup (queue list, draft editor, Approve queued, capacity line); `xerm task add|list|approve`. Acceptance: `scripts/test-tasks.sh` queues a task against a fake launcher and proves it does not start until approved.

---

## Plan 4: Hours and WakaTime

**Goal:** working-hours tracking and the opt-in WakaTime link.

**Files:** `internal/hours/{store,compute,idle}.go`, `internal/waka/{read,push}.go`, `lib/xerm_ui/hours.py`, ops `hours.week|hours.today|hours.settings`, `cmd/xerm/hours.go`.

- **4.1 Agent time:** from transcript activity buckets: merge activity slots into intervals (gap ≥ 10 min splits), per project/task; settings: working hours + timezone. Tests: `TestIntervalMergeAndSplit`, `TestOutsideHoursTotal`, `TestDSTBoundaryDay`.
- **4.2 Hands-on time:** X11 idle via the XScreenSaver extension using `xprintidle` if present, else a pure-Go X11 query is out of scope: fall back to "agent time only". Tests with an injectable idle source.
- **4.3 WakaTime pull:** read key from `~/.wakatime.cfg`, `GET /api/v1/users/current/summaries` (Basic auth), cache 15 min, never log the key. Tests against `httptest.Server`: `TestPullParsesSummaries`, `TestMissingKeyDisablesPanel`, `TestKeyNeverInLogsOrErrors`.
- **4.4 WakaTime push (off by default):** only time WakaTime cannot see (non-Claude agents, manual timers, task time) as heartbeats `category: "ai coding"`, `entity: <project dir name>`, no file contents; dedupe by (project, minute). Tests: `TestPushSkipsClaudeSessions` (wakatime-cli already parses them), `TestPushDisabledByDefault`, `TestPushPayloadHasNoPaths`.
- **4.5 UI + export:** hours screen per mockup; `xerm hours --week` and Markdown/CSV export. Acceptance script feeds a fixture day and compares to expected totals.

---

## Plan 5: Conversations and Map

**Goal:** readable conversation threads with search, and the file graph.

**Files:** `internal/convo/{thread,index,search}.go`, `internal/graph/{scan,links,imports,layout,cache}.go`, ops `convo.list|convo.get|convo.search|graph.get|graph.local`, `lib/xerm_ui/{conversations,map}.py`.

- **5.1 Thread builder:** from a transcript, produce turns `{role, time, text, tools: grouped counts (read N files, ran N commands, skill X)}` plus a "What it did" summary (files changed with line counts from Edit/Write inputs, method, open questions, tokens). Tail-read for big files, paginate. Tests: `TestGroupsToolRuns`, `TestSummaryFilesAndCounts`, `TestBigFileOnlyLoadsRequestedPage`.
- **5.2 Index and search:** incremental inverted index of prompts and agent text for the last 14 days under `~/.local/share/xerm/index/`; `convo.search` returns session+turn hits. Tests: `TestIncrementalIndexOnlyNewLines`, `TestSearchRanksRecentFirst`.
- **5.3 Graph scan:** nodes = files in registered projects (respect `.gitignore`, cap 2,000), edges = markdown links + `[[wikilinks]]`, Python/JS/TS/Go imports (regex), and "edited together" from `Session.Files` per turn. Tests with a fixture repo: `TestMarkdownAndWikilinks`, `TestImportsPerLanguage`, `TestEditedTogetherEdges`, `TestIgnoresNodeModules`, `TestCapsNodeCount`.
- **5.4 Layout and cache:** deterministic force layout (Barnes-Hut or grid-binned) computed in Go, cached by content hash, recomputed on change; communities by label propagation. Tests: `TestLayoutDeterministic`, `TestCommunitiesStableAcrossRuns`, `TestLayout2000NodesUnder2s`.
- **5.5 Optional layers:** load graphify `graph.json` and tawn wiki graph when present (read-only, schema-tolerant). Tests with sample files and with garbage.
- **5.6 UI:** conversations screen (list, thread, "What it did") and map screen (Cairo drawing, filters, local graph depth, backlinks panel, open in Sublime) per the mockups.

---

## Plan 6: Toolbox, reports, MCP, cutover

**Goal:** finish the feature set and replace the old Sublime dashboard.

**Files:** `internal/toolbox/*.go`, `internal/report/*.go`, `internal/mcp/server.go`, `cmd/xerm/{report,mcp,cutover}.go`, `lib/xerm_ui/toolbox.py`, `docs/CUTOVER.md`.

- **6.1 Toolbox (read-only):** MCP health from Claude config + `claude mcp list`-style status where available + idle memory by process-name match; hook cost from hook records + `post-tool-hook` process inspection; skills usage. Tests with fixtures.
- **6.2 Reports:** daily/weekly Markdown (what each agent did, hours, tokens). Test: golden report for a fixture day.
- **6.3 xerm MCP server:** stdio MCP exposing `list_tasks`, `claim_task`, `report_progress`; read/write only xerm's own task store. Protocol tests with canned JSON-RPC.
- **6.4 Cutover:** `xerm cutover --check` runs the parity checklist (status bar text and latency, `Ctrl+Alt+D` focus < 300 ms, click-to-open, single notification per transition, send-file works, idle CPU/RAM not worse than the old dashboard, "xerm not running" state); `xerm cutover --apply` (with confirmation and backups) installs the binary and service, writes `~/.config/xerm/env` with `XERM_NOTIFY=1` and stops `agentd`, installs `xerm_client.py` into Sublime, runs `xerm tap install`, disables `claude_dashboard.py` and `claude_edits`' dashboard hooks, and `--rollback` restores. Tests with a temp HOME.
- **6.5 Final:** docs (`README`, `INSTALL`), `.deb` optional, version tag, full-branch review.
