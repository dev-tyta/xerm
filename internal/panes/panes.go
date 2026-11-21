// Package panes maps agent sessions to the tmux panes they run in, so the window can attach a terminal,
// capture the pane and send keys to the right agent. Agents outside tmux are simply not in the result.
package panes

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"

	"xerm/internal/session"
)

// Pane is where an agent runs. Keys are always sent to ID (%N), never to the session name: a session
// name targets whichever pane is active and prefix-matches other sessions.
type Pane struct {
	Tmux string `json:"tmux"` // tmux session name (for attaching a terminal)
	ID   string `json:"id"`   // tmux pane id, e.g. %3 (for capture and send-keys)
	PID  int    `json:"pid"`  // the agent (claude) process id, 0 if unknown
}

// Target is what to pass to tmux -t.
func (p Pane) Target() string {
	if p.ID != "" {
		return p.ID
	}
	return "=" + p.Tmux // exact session match, never a prefix
}

// Runner runs a command and returns its stdout (tmux in production, a fake in tests).
type Runner interface {
	Output(name string, args ...string) ([]byte, error)
}

type execRunner struct{}

func (execRunner) Output(name string, args ...string) ([]byte, error) {
	return exec.Command(name, args...).Output()
}

// Resolver finds the pane for each session.
type Resolver struct {
	ProcRoot          string
	Run               Runner
	RegistryPath      string          // optional JSON written by the xerm launcher
	ExtraSessionsDirs func() []string // session folders of the other Claude accounts
	SessionsDir       string          // Claude Code's ~/.claude/sessions: <pid>.json holds the exact session id of that process

	mu    sync.Mutex
	forks map[string]string
}

// New returns a Resolver for the real system.
func New() *Resolver {
	data := os.Getenv("XERM_DATA")
	if data == "" {
		home, _ := os.UserHomeDir()
		data = filepath.Join(home, ".local", "share", "xerm")
	}
	home, _ := os.UserHomeDir()
	return &Resolver{ProcRoot: "/proc", Run: execRunner{}, RegistryPath: filepath.Join(data, "panes.json"),
		SessionsDir: filepath.Join(home, ".claude", "sessions")}
}

type regEntry struct {
	Tmux string `json:"tmux"`
	CWD  string `json:"cwd"`
	SID  string `json:"sid"`
}

func (r *Resolver) registry() []regEntry {
	if r.RegistryPath == "" {
		return nil
	}
	b, err := os.ReadFile(r.RegistryPath)
	if err != nil {
		return nil
	}
	var f struct {
		Panes []regEntry `json:"panes"`
	}
	if json.Unmarshal(b, &f) != nil {
		return nil
	}
	return f.Panes
}

type proc struct {
	tmux, paneID string
	panePID      int
	pid          int
	cwd          string
	sid          string // from --resume <id> or --session-id <id>, or the process's own session file
	from         string // the session it was resumed from (it continues as a new id)
	kind         string // "claude" or "opencode"
}

func (r *Resolver) children(pid int) []int {
	tasks, _ := os.ReadDir(filepath.Join(r.ProcRoot, strconv.Itoa(pid), "task"))
	var out []int
	for _, t := range tasks {
		b, err := os.ReadFile(filepath.Join(r.ProcRoot, strconv.Itoa(pid), "task", t.Name(), "children"))
		if err != nil {
			continue
		}
		for _, f := range strings.Fields(string(b)) {
			if n, err := strconv.Atoi(f); err == nil {
				out = append(out, n)
			}
		}
	}
	return out
}

// agentProcs finds claude processes in a pane: the pane's own process (a pane started with claude as its
// command) and every descendant.
func (r *Resolver) agentProcs(name, id string, panePID int) []proc {
	var out []proc
	seen := map[int]bool{panePID: true}
	queue := []int{panePID}
	if p, ok := r.agent(panePID); ok {
		p.tmux, p.paneID, p.panePID = name, id, panePID
		out = append(out, p)
	}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		for _, c := range r.children(cur) {
			if seen[c] {
				continue
			}
			seen[c] = true
			queue = append(queue, c)
			if p, ok := r.agent(c); ok {
				p.tmux, p.paneID, p.panePID = name, id, panePID
				out = append(out, p)
			}
		}
	}
	return out
}

func (r *Resolver) agent(pid int) (proc, bool) {
	dir := filepath.Join(r.ProcRoot, strconv.Itoa(pid))
	args := bytes.Split(bytes.TrimRight(readFile(filepath.Join(dir, "cmdline")), "\x00"), []byte{0})
	comm := strings.TrimSpace(string(readFile(filepath.Join(dir, "comm"))))
	kind := ""
	switch {
	case comm == "claude" || (len(args) > 0 && filepath.Base(string(args[0])) == "claude"):
		kind = "claude"
	case comm == "opencode" || (len(args) > 0 && filepath.Base(string(args[0])) == "opencode"):
		for _, a := range args[1:] { // the background server is not a session
			if string(a) == "serve" || string(a) == "service" {
				return proc{}, false
			}
		}
		kind = "opencode"
	default:
		return proc{}, false
	}
	p := proc{pid: pid, kind: kind}
	p.cwd, _ = os.Readlink(filepath.Join(dir, "cwd"))
	dirs := []string{r.SessionsDir}
	if r.ExtraSessionsDirs != nil {
		dirs = append(dirs, r.ExtraSessionsDirs()...)
	}
	// the command line first: a process started with --resume names the session it was resumed FROM, which Claude then forks into a
	// new id; the process's own session file holds the id it really writes to, so that one wins when it exists
	for i := 0; i+1 < len(args); i++ {
		if a := string(args[i]); a == "--resume" || a == "-r" || a == "--session-id" || (kind == "opencode" && (a == "--session" || a == "-s")) {
			p.sid = string(args[i+1])
		}
	}
	for _, d := range dirs {
		if d == "" {
			continue
		}
		var sf struct {
			PID       int    `json:"pid"`
			SessionID string `json:"sessionId"`
		}
		if b, err := os.ReadFile(filepath.Join(d, strconv.Itoa(pid)+".json")); err == nil &&
			json.Unmarshal(b, &sf) == nil && sf.PID == pid && sf.SessionID != "" {
			if p.sid != "" && p.sid != sf.SessionID {
				p.from = p.sid
			}
			p.sid = sf.SessionID
			break
		}
	}
	return p, true
}

// SessionDirs lists every Claude sessions folder (the default account and the others).
func (r *Resolver) SessionDirs() []string {
	var out []string
	if r.SessionsDir != "" {
		out = append(out, r.SessionsDir)
	}
	if r.ExtraSessionsDirs != nil {
		out = append(out, r.ExtraSessionsDirs()...)
	}
	return out
}

func readFile(p string) []byte {
	b, _ := os.ReadFile(p)
	return b
}

type paneInfo struct {
	name, id string
	pid      int
}

// Resolve returns the pane of every session xerm can safely identify, keyed by session id. When it
// cannot be sure which agent a process belongs to (several processes in one project, no session id on
// the command line) the agent is left out, which makes it read-only.
// Forks says which session each running one was resumed from (old id -> new id). The old one is the same conversation and is
// not listed again.
func (r *Resolver) Forks() map[string]string {
	r.mu.Lock()
	defer r.mu.Unlock()
	out := make(map[string]string, len(r.forks))
	for k, v := range r.forks {
		out[k] = v
	}
	return out
}

func (r *Resolver) Resolve(views []session.View) map[string]Pane {
	out := map[string]Pane{}
	raw, err := r.Run.Output("tmux", "list-panes", "-a", "-F", "#{session_name}|#{pane_id}|#{pane_pid}")
	if err != nil {
		return out
	}
	var panes []paneInfo
	var procs []proc
	for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		f := strings.Split(line, "|")
		if len(f) != 3 {
			continue
		}
		pid, perr := strconv.Atoi(strings.TrimSpace(f[2]))
		if perr != nil || f[1] == "" {
			continue
		}
		panes = append(panes, paneInfo{f[0], f[1], pid})
		procs = append(procs, r.agentProcs(f[0], f[1], pid)...)
	}
	viewBySID := map[string]session.View{}
	for _, v := range views {
		viewBySID[v.SID] = v
	}
	forks := map[string]string{}
	for _, p := range procs {
		if p.from != "" && p.sid != "" {
			forks[p.from] = p.sid
		}
	}
	r.mu.Lock()
	r.forks = forks
	r.mu.Unlock()
	claimed := map[int]bool{}
	// 1. exact session id on the process command line
	for i, p := range procs {
		if v, ok := viewBySID[p.sid]; ok && p.sid != "" {
			out[v.SID] = Pane{Tmux: p.tmux, ID: p.paneID, PID: p.pid}
			claimed[i] = true
		}
	}
	// 2. registry written by the launcher, only while that tmux session still exists and has one pane
	for _, e := range r.registry() {
		if _, done := out[e.SID]; done || e.Tmux == "" {
			continue
		}
		if _, ok := viewBySID[e.SID]; !ok {
			continue
		}
		var in []paneInfo
		for _, pi := range panes {
			if pi.name == e.Tmux {
				in = append(in, pi)
			}
		}
		if len(in) == 1 {
			out[e.SID] = Pane{Tmux: e.Tmux, ID: in[0].id}
		}
	}
	// 3. same working directory: only when exactly one unidentified claude runs there and exactly one
	// still-open session could be it (the newest); otherwise stay read-only.
	byCWD := map[string][]int{}
	for i, p := range procs {
		if !claimed[i] && p.cwd != "" {
			byCWD[p.cwd] = append(byCWD[p.cwd], i)
		}
	}
	for cwd, idx := range byCWD {
		if len(idx) != 1 {
			continue
		}
		var best *session.View
		for _, v := range views {
			if v.CWD != cwd || (procs[idx[0]].kind != "" && v.Agent != "" && v.Agent != procs[idx[0]].kind) {
				continue // an OpenCode process is never a Claude session, and the other way round
			}
			if _, taken := out[v.SID]; taken {
				continue
			}
			v := v
			if best == nil || v.LastTS > best.LastTS {
				best = &v
			}
		}
		if best != nil {
			p := procs[idx[0]]
			out[best.SID] = Pane{Tmux: p.tmux, ID: p.paneID, PID: p.pid}
		}
	}
	return out
}

// Orphan is a claude process in a tmux pane that matches no session on the board: it has not been given a
// prompt yet (no transcript) or its session cannot be identified. It still holds memory, so xerm lists it.
type Orphan struct {
	Kind         string // "claude" or "opencode"
	Tmux, PaneID string
	PID          int
	CWD          string
}

// Orphans returns the claude processes in tmux panes that Resolve could not match to any of views.
func (r *Resolver) Orphans(views []session.View) []Orphan {
	raw, err := r.Run.Output("tmux", "list-panes", "-a", "-F", "#{session_name}|#{pane_id}|#{pane_pid}")
	if err != nil {
		return nil
	}
	// Only sessions with a running process can own a running pane: an ended session in the same folder must
	// not claim it, and neither may a line xerm made up for an orphan.
	var real []session.View
	for _, v := range views {
		if v.Live && !strings.HasPrefix(v.SID, "pane:") {
			real = append(real, v)
		}
	}
	views = real
	matched := map[string]bool{}
	for _, p := range r.Resolve(views) {
		matched[p.ID] = true
	}
	known := map[string]bool{}
	for _, v := range views {
		known[v.SID] = true
	}
	var out []Orphan
	for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		f := strings.Split(line, "|")
		if len(f) != 3 {
			continue
		}
		pid, perr := strconv.Atoi(strings.TrimSpace(f[2]))
		if perr != nil || f[1] == "" || matched[f[1]] {
			continue
		}
		for _, p := range r.agentProcs(f[0], f[1], pid) {
			if p.sid == "" || !known[p.sid] {
				out = append(out, Orphan{Kind: p.kind, Tmux: f[0], PaneID: f[1], PID: p.pid, CWD: p.cwd})
				break
			}
		}
	}
	return out
}

// NewForTest returns a Resolver that reports the given forks (used by other packages' tests).
func NewForTest(forks map[string]string) *Resolver { return &Resolver{forks: forks} }
