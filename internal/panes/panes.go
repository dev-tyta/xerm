// Package panes maps agent sessions to the tmux panes they run in, so the window can attach a terminal,
// capture the pane and send keys to the right agent. Agents outside tmux are simply not in the result.
package panes

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"

	"xerm/internal/session"
)

// Pane is where an agent runs.
type Pane struct {
	Tmux string `json:"tmux"` // tmux session name
	PID  int    `json:"pid"`  // the agent (claude) process id, 0 if unknown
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
	ProcRoot     string
	Run          Runner
	RegistryPath string // optional JSON written by the xerm launcher
}

// New returns a Resolver for the real system.
func New() *Resolver {
	data := os.Getenv("XERM_DATA")
	if data == "" {
		home, _ := os.UserHomeDir()
		data = filepath.Join(home, ".local", "share", "xerm")
	}
	return &Resolver{ProcRoot: "/proc", Run: execRunner{}, RegistryPath: filepath.Join(data, "panes.json")}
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
	tmux    string
	panePID int
	pid     int
	cwd     string
	resume  string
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

func (r *Resolver) agentProcs(name string, panePID int) []proc {
	var out []proc
	seen := map[int]bool{panePID: true}
	queue := []int{panePID}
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
				p.tmux, p.panePID = name, panePID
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
	if comm != "claude" && (len(args) == 0 || filepath.Base(string(args[0])) != "claude") {
		return proc{}, false
	}
	p := proc{pid: pid}
	p.cwd, _ = os.Readlink(filepath.Join(dir, "cwd"))
	for i := 0; i+1 < len(args); i++ {
		if a := string(args[i]); a == "--resume" || a == "-r" {
			p.resume = string(args[i+1])
		}
	}
	return p, true
}

func readFile(p string) []byte {
	b, _ := os.ReadFile(p)
	return b
}

// Resolve returns the pane of every managed session, keyed by session id.
func (r *Resolver) Resolve(views []session.View) map[string]Pane {
	out := map[string]Pane{}
	usedTmux := map[string]bool{}
	for _, v := range views {
		for _, e := range r.registry() {
			if e.SID == v.SID && e.Tmux != "" {
				out[v.SID] = Pane{Tmux: e.Tmux}
				usedTmux[e.Tmux] = true
			}
		}
	}
	raw, err := r.Run.Output("tmux", "list-panes", "-a", "-F", "#{session_name}|#{pane_pid}")
	if err != nil {
		return out
	}
	var procs []proc
	for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		name, pidStr, ok := strings.Cut(line, "|")
		pid, perr := strconv.Atoi(strings.TrimSpace(pidStr))
		if !ok || perr != nil || usedTmux[name] {
			continue
		}
		procs = append(procs, r.agentProcs(name, pid)...)
	}

	claimed := map[int]bool{}
	for i, p := range procs { // exact match on --resume <session id>
		if p.resume == "" {
			continue
		}
		for _, v := range views {
			if _, done := out[v.SID]; !done && v.SID == p.resume {
				out[v.SID] = Pane{Tmux: p.tmux, PID: p.pid}
				claimed[i] = true
			}
		}
	}
	// Remaining processes pair with remaining sessions of the same cwd: lower pane pid (started first)
	// with the session that started first.
	byCWD := map[string][]int{}
	for i, p := range procs {
		if !claimed[i] && p.cwd != "" {
			byCWD[p.cwd] = append(byCWD[p.cwd], i)
		}
	}
	for cwd, idx := range byCWD {
		sort.Slice(idx, func(a, b int) bool { return procs[idx[a]].panePID < procs[idx[b]].panePID })
		var vs []session.View
		for _, v := range views {
			if _, done := out[v.SID]; !done && v.CWD == cwd {
				vs = append(vs, v)
			}
		}
		sort.Slice(vs, func(a, b int) bool { return vs[a].FirstTS < vs[b].FirstTS })
		for k := 0; k < len(idx) && k < len(vs); k++ {
			p := procs[idx[k]]
			out[vs[k].SID] = Pane{Tmux: p.tmux, PID: p.pid}
		}
	}
	return out
}
