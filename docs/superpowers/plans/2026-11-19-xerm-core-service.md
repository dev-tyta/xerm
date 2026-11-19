# xerm Core Service Implementation Plan (Plan 1 of 6)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the always-on Go service and CLI that match today's Python agent tracker (status, plan, notifications, system culprit), add method extraction (skills, MCP, sub-agents, mode, hooks, usage), the session-limit early warning with handoff generation, and a tar.gz installer, with a Sublime status-bar client on top.

**Architecture:** One static Go binary `xerm` (subcommands: `daemon`, `status`, `doctor`, `handoff`, `tap`). The daemon incrementally tail-reads agent transcripts, keeps sessions in memory, serves them over a Unix socket (newline-delimited JSON, with a subscribe stream), and sends desktop notifications. Later plans add the GTK window, tasks, hours, conversations and map on top of the same socket.

**Tech Stack:** Go 1.27.4 (installed to `~/.local/go`), standard library only (no CGO, no third-party modules), systemd user service, Python 3 for the Sublime client and the reference-output script.

**Spec:** `docs/superpowers/specs/2026-11-19-xerm-design.md` and `docs/superpowers/specs/2026-11-19-xerm-features-addendum.md`. Behavioral reference: `~/.config/sublime-text/tools/claude_tracker.py`, `agentd.py`, `sysmon.py`.

## Global Constraints

- Idle daemon RSS ≤ 15 MB; cold scan of a 200 MB transcript < 2 s (head 256 KB + last 8 MB only for files > 24 MB).
- Transcripts and `~/.claude/settings.json` are read-only except the explicit `xerm tap install` (timestamped backup first). The daemon writes only under `~/.local/share/xerm/` and `$XDG_RUNTIME_DIR`.
- No network calls. No telemetry.
- Status thresholds copied from the reference: tool pending ≥ 20 s means `waiting`; a working turn silent ≥ 120 s means `waiting`.
- Single binary `xerm` (a change from the design's two binaries: the daemon is `xerm daemon`). `CGO_ENABLED=0`; builds for `linux/amd64` and `linux/arm64`.
- Socket path: `$XDG_RUNTIME_DIR/xerm.sock` (mode 0600). Data dir: `~/.local/share/xerm/`. Live usage files: `~/.local/share/xerm/live/<session_id>.json`.
- Handoff files are written only on explicit command (or the setting `auto_save_handoff=true`).
- Tests use synthetic fixtures; never copy real transcripts into the repo.

## Review Focus

1. A transcript whose last line is half-written (the agent is mid-write): the reader must not parse it, and must pick it up whole on the next scan. Pinned in Task 3.
2. A `>200 MB` transcript: must stay tail-read and fast, and keep correct cwd/title from the head. Pinned in Task 3.
3. A session with no prompt or no cwd (empty or aborted): must not appear in results. Pinned in Task 4.
4. `~/.claude/settings.json` missing, empty, or invalid JSON when installing the usage tap: must refuse without modifying anything. Pinned in Task 9.
5. The usage tap when `xerm` itself fails or the chained status-line command is missing: Claude Code's status line must still render and exit 0. Pinned in Task 9.

---

### Task 1: Toolchain and repo scaffold

**Files:**
- Create: `go.mod`, `cmd/xerm/main.go`, `scripts/get-go.sh`, `Makefile`, `.gitignore` (append `/bin/`)
- Test: `cmd/xerm/main_test.go`

**Interfaces:**
- Produces: `main()` dispatching subcommands via `run(args []string, stdout, stderr io.Writer) int`; later tasks register commands in a `commands map[string]func(args []string, out, errw io.Writer) int`.

- [ ] **Step 1: Write failing test** `TestRunUnknownCommandExits2` (`run([]string{"nope"}, ...)` returns 2 and stderr contains `unknown command`) and `TestRunNoArgsPrintsUsage` (returns 0, stdout contains `xerm daemon`).
- [ ] **Step 2: Run** `go test ./cmd/xerm` — Expected: FAIL (no go toolchain yet is also a failure; do Step 3 first if `go` is missing).
- [ ] **Step 3: Write `scripts/get-go.sh`** to download `go1.27.4.linux-<arch>.tar.gz` from go.dev, verify the published sha256, extract to `~/.local/go`; run it. Module name `xerm`, `go 1.27`.
- [ ] **Step 4: Implement `run` and `commands`** in `cmd/xerm/main.go` (usage text lists daemon, status, doctor, handoff, tap).
- [ ] **Step 5: Run** `~/.local/go/bin/go test ./... && go build -o bin/xerm ./cmd/xerm` — Expected: PASS, binary exists.
- [ ] **Step 6: Commit** `chore: scaffold xerm Go module and toolchain script`.

### Task 2: Session model and transcript record parser

**Files:**
- Create: `internal/session/model.go`, `internal/transcript/parse.go`
- Test: `internal/transcript/parse_test.go`, `testdata/transcripts/basic.jsonl`

**Interfaces:**
- Produces:
  - `type Status string` with consts `Working`, `Waiting`, `Done`, `Idle`.
  - `type Session struct { ID, CWD, Branch, Title, Prompt, Text string; FirstTS, LastTS float64; Pending *Pending; Turn string; Tasks []Task; ToolCalls int; Buckets map[int64]int; Method Method }` where `Pending{ID, Summary string; TS float64}`, `Task{Subject, Status string}`, `Method{Mode, Model string; Skills map[string]int; MCP map[string]map[string]int; SubAgents map[string]int; Hooks map[string]int; ContextTokens int}`.
  - `func Apply(s *Session, line []byte) error` — applies one JSONL record.

- [ ] **Step 1: Write failing tests** with a fixture of synthetic records: `TestApplyUserPromptSetsPromptAndWorking`, `TestApplyToolUseSetsPendingAndCountsBucket` (bucket key is `ts/600`), `TestApplyToolResultClearsPending`, `TestApplyEndTurnSetsDone`, `TestApplyTaskCreateUpdateBuildsPlan` (TaskCreate then TaskUpdate completed → one `completed` task), `TestApplyTodoWriteReplacesPlan`, `TestApplyIgnoresSidechain`, `TestApplyKeepsFirstCWDOnly`.
- [ ] **Step 2: Run** `go test ./internal/transcript` — Expected: FAIL (package missing).
- [ ] **Step 3: Implement `Apply`** mirroring `claude_tracker._apply` and `_task_event` (reference file); tool summary strings as in `_tool_summary`.
- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** `feat: transcript record parser`.

### Task 3: Incremental tail reader

**Files:**
- Create: `internal/transcript/reader.go`
- Test: `internal/transcript/reader_test.go`

**Interfaces:**
- Consumes: `Apply` from Task 2.
- Produces: `type Reader struct{...}`; `func NewReader(path string) *Reader`; `func (r *Reader) Poll(s *Session) (changed bool, err error)` reading new complete lines since the last offset; constants `BigFile = 24<<20`, `HeadBytes = 256<<10`, `TailBytes = 8<<20`.

- [ ] **Step 1: Write failing tests:** `TestPollReadsOnlyNewLines` (append then poll twice, second poll applies only the new line); `TestPollIgnoresPartialLastLine` (write half a JSON line, poll → no change; complete it, poll → applied once) — Review Focus 1; `TestPollBigFileReadsHeadAndTail` (generate a 40 MB file in `t.TempDir`: head has cwd/title/first timestamp, last line is a prompt; assert cwd/title kept, plan reset, and elapsed < 2 s) — Review Focus 2; `TestPollTruncatedFileRestarts` (file shrinks → state reset).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** offset tracking, `bytes.LastIndexByte` for the final newline, head-then-seek for big files (drop the partial line at the cut), plan cleared after a seek.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat: incremental transcript reader with big-file tail mode`.

### Task 4: Status machine, store, drop-in adapter, Python parity

**Files:**
- Create: `internal/session/status.go`, `internal/session/store.go`, `internal/dropin/dropin.go`, `tools/ref_dump.py`
- Test: `internal/session/store_test.go`, `internal/dropin/dropin_test.go`, `testdata/golden/*.json`

**Interfaces:**
- Consumes: `Reader`, `Session`.
- Produces: `func StatusOf(s *Session, now float64) Status` (rules per Global Constraints); `type Store struct{...}`; `func NewStore(projectsRoot, dropinDir string) *Store`; `func (st *Store) Scan(now time.Time, hours float64) []View`; `type View struct{ SID, Agent, Project, CWD, Branch, Title, Prompt, Text string; Status Status; AgeSec int; ToolCalls int; Now *Pending; Tasks []Task; Activity []int; Method Method; ResumeCmd string }`.

- [ ] **Step 1: Write `tools/ref_dump.py`**: runs the Python reference `claude_tracker` over a fixtures directory and writes the `public()` JSON per session to `testdata/golden/<name>.json`; run it once to create goldens from the synthetic fixtures in `testdata/transcripts/`.
- [ ] **Step 2: Write failing tests:** `TestStatusWorkingWaitingDoneIdle` (table: pending 5 s → working, 25 s → waiting, end_turn → done, working turn silent 130 s → waiting); `TestScanMatchesPythonGolden` (for each fixture, compare status, project, plan, tool_calls, activity to the golden); `TestScanSkipsSessionsWithoutPromptOrCWD` — Review Focus 3; `TestDropinStatusDowngrade` (a `working` drop-in not refreshed for 120 s reports `waiting`); `TestDropinBadJSONIgnored`.
- [ ] **Step 3: Implement** store with one `Reader` and `Session` per file (cache by path, drop vanished files), drop-in adapter matching the format in `claude_tracker._dropins`, project name = basename of cwd, `ResumeCmd` = `cd '<cwd>' && claude --resume <id>`.
- [ ] **Step 4: Run** `go test ./internal/...` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: status machine, store and drop-in adapter with Python parity tests`.

### Task 5: Method extraction (skills, MCP, sub-agents, mode, hooks, usage)

**Files:**
- Modify: `internal/transcript/parse.go`, `internal/session/model.go`
- Test: `internal/transcript/method_test.go`, `testdata/transcripts/method.jsonl`

**Interfaces:**
- Consumes/extends: `Method` fields from Task 2. `View.Method` exposes them.

- [ ] **Step 1: Write failing tests:** `TestSkillToolUseCountsSkill` (`Skill` tool_use with `input.skill=impeccable` → `Skills["impeccable"]==1`); `TestMCPToolUseGroupedByServer` (`mcp__figma__get_design_context` → `MCP["figma"]["get_design_context"]==1`); `TestTaskToolUseCountsSubAgent`; `TestPermissionModeRecordSetsMode` (`type:"permission-mode"` → last value wins); `TestHookAttachmentCounted` (`attachment.hookName` → `Hooks[name]++`); `TestUsageSetsContextTokens` (assistant `message.usage` input+cache tokens → `ContextTokens`) and `TestModelRecorded`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** in `Apply`; field shapes as observed in real records (`tool_use.name`, `input.skill`, `permission-mode.permissionMode`, `attachment.hookName`, `message.usage`).
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat: extract skills, MCP, sub-agents, mode, hooks and usage`.

### Task 6: System sampler and culprit

**Files:**
- Create: `internal/sysmon/sysmon.go`
- Test: `internal/sysmon/sysmon_test.go`, `testdata/proc/` (fake `/proc` tree)

**Interfaces:**
- Produces: `type Sampler struct{ ProcRoot string; ... }`; `func (s *Sampler) Sample() Snapshot`; `Snapshot{Mem Mem; CPUPct int; PSI PSI; Slow *Slow; TopMem []Group; TopCPU []Group}`.

- [ ] **Step 1: Write failing tests on a fake `/proc`:** `TestGroupsChromeAsOneApp`, `TestPrivateMemoryExcludesShared` (resident − shared), `TestSlowMemoryWhenPSIHigh` (psi mem ≥ 5 → `Slow.Kind=="memory"`, who = biggest group), `TestSlowCPUNeedsThirtyPercentCulprit`, `TestInlinePythonNamedByInterpreter` (`python3 -c` → `python3 -c`, never the code).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** by porting `sysmon.py` (stat + statm per process, name map, interpreter naming).
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat: system sampler and slowness culprit`.

### Task 7: Socket server, client, daemon, CLI

**Files:**
- Create: `internal/ipc/proto.go`, `internal/ipc/server.go`, `internal/ipc/client.go`, `cmd/xerm/daemon.go`, `cmd/xerm/status.go`, `cmd/xerm/doctor.go`
- Test: `internal/ipc/ipc_test.go`, `cmd/xerm/status_test.go`

**Interfaces:**
- Produces: request `{"op":"status"|"subscribe"|"ping"}`; response `{"ts":float,"counts":{working,waiting,done,idle int},"sessions":[View],"sys":Snapshot}`; `func Serve(ctx, path string, src Source) error`; `func Dial(path string) (*Client, error)`; `Client.Status() (Reply, error)`; `Client.Subscribe() (<-chan Reply, error)` (a reply on every change, at most one per 2 s).
- `xerm status --short` prints `Agents ▶n ⚠n ✔n` (exact text the Sublime status bar shows today); `xerm doctor` prints one line per check (socket reachable, projects dir readable, tmux present, notify-send present, WakaTime key present, usage tap installed).

- [ ] **Step 1: Write failing tests:** `TestServeStatusRoundTrip`, `TestSubscribeSendsOnChangeOnly`, `TestStaleSocketReplaced` (leftover socket file from a dead process is removed; a live one is refused), `TestStatusShortFormat` (`Agents ▶1 ⚠2 ✔3`), `TestStatusWhenDaemonDownExits1WithMessage`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** server (mode 0600, one goroutine per client), daemon loop (scan every 3 s, sysmon every 4 s), client, commands.
- [ ] **Step 4: Run** `go test ./...` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: unix socket protocol, daemon and status/doctor CLI`.

### Task 8: Notifications

**Files:**
- Create: `internal/notify/notify.go`
- Test: `internal/notify/notify_test.go`

**Interfaces:**
- Produces: `type Notifier interface{ Send(title, body, key string) }`; `func Watch(prev map[string]Status, views []View, n Notifier, on map[Status]bool) map[string]Status` — fires once per transition into a watched status, never on the first scan.

- [ ] **Step 1: Write failing tests:** `TestNoNotificationOnFirstScan`, `TestNotifiesOnTransitionToWaiting`, `TestNoDuplicateWhileStillWaiting`, `TestNotifyBodyUsesPendingSummary`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** `Watch` plus an `exec` notifier calling `notify-send -a Agents -t 8000 -h string:x-canonical-private-synchronous:agent-<key>`. **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat: needs-you notifications`.

### Task 9: Usage tap, burn rate, early warning

**Files:**
- Create: `internal/usage/live.go`, `internal/usage/burn.go`, `cmd/xerm/tap.go`
- Test: `internal/usage/usage_test.go`, `cmd/xerm/tap_test.go`

**Interfaces:**
- Produces: `type Live struct{ SessionID string; FiveHourPct, SevenDayPct float64; FiveHourResets, SevenDayResets int64; ContextPct float64; CostUSD float64; UpdatedAt int64 }`; `func ReadLive(dir string) []Live`; `func BurnRate(samples []Sample) (pctPerHour float64)`; `func TimeToLimit(pct, rate float64) time.Duration`; `func Warnings(l Live, th Thresholds, now time.Time) []Warning` (80% prepare-handoff, 90% or <30 min offer-pause).
- CLI: `xerm tap [--chain "<cmd>"]` (reads status-line JSON on stdin, writes `live/<session_id>.json` atomically, runs the chained command with the same stdin and prints its output); `xerm tap install|uninstall`.

- [ ] **Step 1: Write failing tests:** `TestTapWritesLiveFileAtomically`; `TestTapPassesStdinToChainAndPrintsItsOutput`; `TestTapExitsZeroWhenXermWriteFails` and `TestTapExitsZeroWhenChainMissing` — Review Focus 5; `TestInstallRefusesMissingSettings`, `TestInstallRefusesInvalidJSON` (file untouched) — Review Focus 4; `TestInstallBacksUpAndWrapsExistingStatusLine` (original command preserved as `--chain`); `TestUninstallRestoresOriginal`; `TestBurnRateFromSamples` (two samples 1 h apart, 60% → 78% → 18 %/h); `TestWarningsAt80And90`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Field paths: `rate_limits.five_hour.used_percentage`, `.resets_at`, `rate_limits.seven_day.*`, `context_window.used_percentage`, `cost.total_cost_usd`, `session_id`. Daemon keeps a 6-hour ring of samples per window. First verify on this machine with a real session that the fields are present; if absent, `doctor` reports "usage fields not provided by this Claude Code version".
- [ ] **Step 4: Run** — PASS. **Step 5: Commit** `feat: usage tap, burn rate and limit warnings`.

### Task 10: Handoff generator

**Files:**
- Create: `internal/handoff/handoff.go`, `cmd/xerm/handoff.go`
- Test: `internal/handoff/handoff_test.go`

**Interfaces:**
- Produces: `func Build(v session.View, git GitInfo) string` (Markdown with sections Where we are, Done, In progress, Next, Files changed, Open questions, Resume); `func Write(dir, content string) (path string, err error)` writing `HANDOFF.md` atomically (never overwrites without keeping `HANDOFF.md.prev`); CLI `xerm handoff <session-id|project> [--write]`.

- [ ] **Step 1: Write failing tests:** `TestBuildContainsPlanProgressAndLastAction`; `TestBuildListsOnlyCompletedTasksUnderDone`; `TestBuildIncludesResumeCommand`; `TestWriteKeepsPreviousFile`; `TestBuildWithNoPlanStillValid`.
- [ ] **Also test and implement `TestDaemonPreparesHandoffOnWarning`:** when `Warnings` returns prepare-handoff for a session, the daemon builds the handoff and stores it at `~/.local/share/xerm/handoffs/<session_id>.md` (never in the project directory) and sends one notification; the project `HANDOFF.md` is only written by `xerm handoff --write` or the user's click.
- [ ] **Step 2–4:** Run (FAIL) → implement (deterministic, no model call; files changed taken from Edit/Write tool inputs collected in `Session.Files`, add that field and fill it in `Apply`) → run (PASS).
- [ ] **Step 5: Commit** `feat: handoff generator`.

### Task 11: Packaging, installer, memory budget

**Files:**
- Create: `scripts/package.sh`, `scripts/install.sh`, `scripts/uninstall.sh`, `scripts/measure.sh`, `share/xerm.service`
- Test: `scripts/test-install.sh`

**Interfaces:**
- Produces: `dist/xerm-<version>-linux-<arch>.tar.gz` (+ `.sha256`) containing `bin/xerm`, `share/systemd/user/xerm.service`, `share/applications/`, `lib/sublime/xerm_client.py` (added in Task 12), `install.sh`, `uninstall.sh`. `install.sh [--prefix DIR] [--apt] [--no-service]`.

- [ ] **Step 1: Write `scripts/test-install.sh`** (fails first): build tarball, extract to a temp dir, run `install.sh --prefix $TMP/.local --no-service` with `HOME=$TMP`, assert `xerm status` fails cleanly with "daemon not running", start `xerm daemon` against a fixture projects dir, assert `xerm status --short` prints `Agents`, run `scripts/measure.sh` and assert idle RSS ≤ 15 MB after 30 s.
- [ ] **Step 2: Run** — FAIL (scripts missing).
- [ ] **Step 3: Implement** `package.sh` (cross-build amd64/arm64, `-trimpath -ldflags "-s -w"`, checksum), `install.sh` (checks python3-gi, gir1.2-gtk-3.0, gir1.2-vte-2.91, tmux; prints the exact `sudo apt install …` line when missing; `--apt` runs it; installs binary, unit, enables `systemctl --user` unit unless `--no-service`), `uninstall.sh` (leaves data dir unless `--purge`), `measure.sh` (reads `VmRSS` of the daemon).
- [ ] **Step 4: Run** `scripts/test-install.sh` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: tar.gz packaging, installer and memory budget check`.

### Task 12: Sublime status-bar client (parity part 1)

**Files:**
- Create: `~/.config/sublime-text/Packages/User/xerm_client.py` (mirrored in this repo at `lib/sublime/xerm_client.py`)
- Test: `tests/sublime/test_client_format.py` (pure-Python, stubs `sublime`)

**Interfaces:**
- Consumes: socket protocol from Task 7. Produces: status-bar key `claude_agents` text `Agents ▶n ⚠n ✔n`; command `xerm_focus` (runs `xerm focus` once the window exists in Plan 2; until then opens the browser dashboard URL as today).

- [ ] **Step 1: Write failing tests:** `test_format_matches_old_dashboard` (same string as `summary_line`), `test_down_daemon_shows_xerm_not_running`, `test_client_never_blocks_ui_thread` (the socket read runs in a worker and the callback uses `set_timeout`).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** subscribe loop in a thread with reconnect backoff. **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat: Sublime status-bar client for xerm`.

---

## Roadmap (separate plans, each shipping working software)

- **Plan 2, Window:** GTK 3 + VTE app `xerm-ui`: Board, Agent view, terminal attach, correction box, approvals with rails, single-instance focus; Sublime `Ctrl+Alt+D` calls `xerm focus`.
- **Plan 3, Tasks and launcher:** task store, queue/approve, tmux launcher with cgroup caps, dependencies, templates, recurring tasks.
- **Plan 4, Hours and WakaTime:** hours store, hands-on time, working hours, pull totals, opt-in push of non-Claude/manual time.
- **Plan 5, Conversations and Map:** conversation index and summaries, search; file graph (links, imports, edited-together), Cairo rendering, graphify/tawn layers.
- **Plan 6, Toolbox, reports, cutover:** toolbox (read-only), daily/weekly reports, xerm MCP server, retire `agentd.py`/`claude_dashboard.py`, parity checklist signed off.

## Self-review notes

- Spec coverage for this plan: scanner/status/notifications/sysmon (Tasks 2–8), method extraction (5), limits and handoff (9–10), packaging and RAM budget (11), Sublime parity part 1 (12). Window, tasks, hours, conversations, map, toolbox, WakaTime and cutover are assigned to Plans 2–6 above.
- Naming checked across tasks: `View`, `Session`, `Method`, `Status`, `Store.Scan`, `Reader.Poll`, `Live`, `Warnings`.
