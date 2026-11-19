// Package launcher starts an approved task as an agent in its own tmux session, inside a systemd scope
// with memory limits. It never runs unless the caller (the approve path) invoked it.
package launcher

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sync"

	"xerm/internal/panes"
	"xerm/internal/tasks"
)

// Launcher starts agents.
type Launcher struct {
	Run      panes.Runner
	Registry string        // panes.json written for the pane resolver
	FreeMB   func() int    // currently available RAM
	FloorMB  int           // never start if it would leave less than this free
	NewID    func() string // session id generator (random v4 by default)
	mu       sync.Mutex
}

// Result describes the started agent.
type Result struct {
	Tmux      string
	SessionID string
}

var (
	safeName = regexp.MustCompile(`[^A-Za-z0-9_-]+`)
	agentOK  = regexp.MustCompile(`^[a-z][a-z0-9-]{0,30}$`)
	modes    = map[string]bool{"": true, "default": true, "plan": true, "acceptEdits": true}
)

func newID() string {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:])
}

func buildPrompt(t tasks.Task) string {
	p := t.Prompt
	if t.FirstSkill != "" {
		p = "Use the " + t.FirstSkill + " skill first.\n\n" + p
	}
	if t.DoneWhen != "" {
		p += "\n\nDone when: " + t.DoneWhen
	}
	return p
}

func (l *Launcher) sessionName(agent, project string) string {
	base := safeName.ReplaceAllString(filepath.Base(project), "_")
	for n := 1; n < 1000; n++ {
		name := fmt.Sprintf("sub-%s-%s-%d", agent, base, n)
		if _, err := l.Run.Output("tmux", "has-session", "-t", name); err != nil {
			return name
		}
	}
	return fmt.Sprintf("sub-%s-%s-x", agent, base)
}

// Launch starts the task's agent. The caller must already have the user's approval.
func (l *Launcher) Launch(t tasks.Task) (Result, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	agent := t.Agent
	if agent == "" {
		agent = "claude"
	}
	switch {
	case !agentOK.MatchString(agent) || agent != "claude":
		return Result{}, fmt.Errorf("agent %q cannot be launched by xerm yet", agent)
	case !modes[t.Mode]:
		return Result{}, fmt.Errorf("unsupported permission mode %q", t.Mode)
	case t.MemMB < 0:
		return Result{}, errors.New("memory limit cannot be negative")
	}
	if fi, err := os.Stat(t.Project); err != nil || !fi.IsDir() {
		return Result{}, fmt.Errorf("project directory %q does not exist", t.Project)
	}
	mem := t.MemMB
	if mem == 0 {
		mem = tasks.DefaultAgentMB
	}
	if l.FreeMB != nil && tasks.Capacity(l.FreeMB(), mem, l.FloorMB) < 1 {
		return Result{}, fmt.Errorf("not enough free memory to start another agent (%d MB free, keeping %d MB spare)", l.FreeMB(), l.FloorMB)
	}
	id := newID()
	if l.NewID != nil {
		id = l.NewID()
	}
	name := l.sessionName(agent, t.Project)
	args := []string{"new-session", "-d", "-s", name, "-c", t.Project, "-e", "SUBLIME_AGENT=" + agent}
	if t.Mode != "" {
		args = append(args, "-e", "PONYTAIL_DEFAULT_MODE="+t.Mode)
	}
	args = append(args, "systemd-run", "--user", "--scope",
		"-p", fmt.Sprintf("MemoryHigh=%dM", mem), "-p", fmt.Sprintf("MemoryMax=%dM", mem*5/4), "-p", "MemorySwapMax=0", "--",
		claudePath(), "--session-id", id)
	if t.Mode != "" {
		args = append(args, "--permission-mode", t.Mode)
	}
	if p := buildPrompt(t); p != "" {
		args = append(args, "--", p)
	}
	if _, err := l.Run.Output("tmux", args...); err != nil {
		return Result{}, fmt.Errorf("could not start the tmux session: %w", err)
	}
	if err := l.register(name, t.Project, id); err != nil {
		return Result{Tmux: name, SessionID: id}, fmt.Errorf("started, but could not register the pane: %w", err)
	}
	return Result{Tmux: name, SessionID: id}, nil
}

type regEntry struct {
	Tmux string `json:"tmux"`
	CWD  string `json:"cwd"`
	SID  string `json:"sid"`
}

func (l *Launcher) register(tmux, cwd, sid string) error {
	var reg struct {
		Panes []regEntry `json:"panes"`
	}
	if b, err := os.ReadFile(l.Registry); err == nil {
		_ = json.Unmarshal(b, &reg) // a corrupt registry is replaced, not trusted
	}
	reg.Panes = append(reg.Panes, regEntry{tmux, cwd, sid})
	if len(reg.Panes) > 200 {
		reg.Panes = reg.Panes[len(reg.Panes)-200:]
	}
	b, _ := json.Marshal(reg)
	if err := os.MkdirAll(filepath.Dir(l.Registry), 0o700); err != nil {
		return err
	}
	tmp := l.Registry + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, l.Registry)
}

// claudePath resolves claude to an absolute path: a tmux server started by the service may lack ~/.local/bin.
func claudePath() string {
	if p, err := exec.LookPath("claude"); err == nil {
		return p
	}
	return "claude"
}
