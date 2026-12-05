// Package launcher starts an approved task as an agent in its own tmux session, inside a systemd scope
// with memory limits. It never runs unless the caller (the approve path) invoked it.
package launcher

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"xerm/internal/panes"
	"xerm/internal/style"
	"xerm/internal/tasks"
)

// Launcher starts agents.
type Launcher struct {
	Run      panes.Runner
	Registry string        // panes.json written for the pane resolver
	FreeMB   func() int    // currently available RAM
	FloorMB  int           // never start if it would leave less than this free
	NewID    func() string // session id generator (random v4 by default)
	Wait     time.Duration // how long to let the agent start before checking it is alive (default 1.5 s)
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
	if err := t.Validate(); err != nil {
		return Result{}, err
	}
	agent := t.Agent
	if agent == "" {
		agent = "claude"
	}
	switch {
	case !agentOK.MatchString(agent) || (agent != "claude" && agent != "opencode"):
		return Result{}, fmt.Errorf("agent %q cannot be launched by xerm yet", agent)
	case !modes[t.Mode]:
		return Result{}, fmt.Errorf("unsupported permission mode %q", t.Mode)
	case t.MemMB < 0:
		return Result{}, errors.New("memory limit cannot be negative")
	}
	if !filepath.IsAbs(t.Project) || strings.Contains(t.Project, "..") {
		return Result{}, fmt.Errorf("project directory %q must be an absolute path", t.Project)
	}
	if fi, err := os.Stat(t.Project); err != nil || !fi.IsDir() {
		return Result{}, fmt.Errorf("project directory %q does not exist", t.Project)
	}
	mem := t.MemMB // 0: size the capacity check on a typical agent and use generous kill limits
	expect := mem
	if expect == 0 {
		expect = tasks.DefaultAgentMB
	}
	high, max := mem, mem*5/4
	if mem == 0 {
		high, max = 1500, 2000 // a long Claude session can pass 1 GB; a tight cap would OOM-kill it
	}
	if l.FreeMB != nil && tasks.Capacity(l.FreeMB(), expect, l.FloorMB) < 1 {
		return Result{}, fmt.Errorf("not enough free memory to start another agent (%d MB free, keeping %d MB spare)", l.FreeMB(), l.FloorMB)
	}
	id := newID()
	if l.NewID != nil {
		id = l.NewID()
	}
	bin := FindBinary(agent)
	if bin == "" && agent == "opencode" {
		home, _ := os.UserHomeDir()
		if p := filepath.Join(home, ".opencode", "bin", "opencode"); executable(p) {
			bin = p
		}
	}
	if bin == "" {
		return Result{}, fmt.Errorf("%s is not installed (or not in ~/.local/bin, ~/.npm-global/bin, ~/.opencode/bin or an nvm folder)", agent)
	}
	sysdRun := FindBinary("systemd-run")
	if sysdRun == "" {
		sysdRun = "systemd-run"
	}
	name := l.sessionName(agent, t.Project)
	args := []string{"new-session", "-d", "-s", name, "-c", t.Project, "-e", "SUBLIME_AGENT=" + agent, "-e", "XERM_AGENT=" + agent, "-e", "XERM_SESSION=" + id, "-e", "PATH=" + PanePath()}
	for _, k := range []string{"DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"} {
		// the tmux server starts from the daemon, which has no terminal; without these the agent cannot reach the
		// clipboard (xclip), so pasting a screenshot into it does nothing
		if v := os.Getenv(k); v != "" {
			args = append(args, "-e", k+"="+v)
		}
	}
	if t.ConfigDir != "" { // run under a specific Claude account; sessions can read XERM_ACCOUNT to know which
		args = append(args, "-e", "CLAUDE_CONFIG_DIR="+t.ConfigDir, "-e", "XERM_ACCOUNT="+t.Account)
	}
	if agent == "opencode" { // its interactive command has no --model flag; the model is chosen through its config
		model := t.Model
		if model == "" {
			model = DefaultOpenCodeModel
		}
		args = append(args, "-e", "OPENCODE_CONFIG_CONTENT="+openCodeConfig(model))
	}
	args = append(args, sysdRun, "--user", "--scope",
		"-p", fmt.Sprintf("MemoryHigh=%dM", high), "-p", fmt.Sprintf("MemoryMax=%dM", max), "-p", "MemorySwapMax=0", "--",
		bin)
	if agent == "opencode" {
		// A private server, so this launch's model and xerm tools apply (the shared background service ignores them).
		args = append(args, "--standalone")
		if p := buildPrompt(t); p != "" && p != "-" {
			args = append(args, "--prompt", p)
		}
	} else if t.Resume != "" {
		id = t.Resume
		args = append(args, "--resume", id)
	} else {
		args = append(args, "--session-id", id)
	}
	if agent == "claude" {
		if t.Mode != "" {
			args = append(args, "--permission-mode", t.Mode)
		}
		if st := style.Apply(nil); len(st) > 0 { // caveman and ponytail, in every account, always
			args = append(args, st...)
		}
		if p := buildPrompt(t); p != "" {
			args = append(args, "--", p)
		}
	}
	cmd, cargs := "tmux", args
	if _, err := l.Run.Output("tmux", "list-sessions"); err != nil {
		// No tmux server yet: this call would start it as a child of the xerm service and trap every
		// session in the service's memory cap. Start the server in its own scope instead.
		cmd, cargs = sysdRun, append([]string{"--user", "--scope", "--quiet", "--", "tmux"}, args...)
	}
	if _, err := l.Run.Output(cmd, cargs...); err != nil {
		return Result{}, fmt.Errorf("could not start the tmux session: %w", err)
	}
	if err := l.verifyAlive(name); err != nil {
		return Result{}, err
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

// verifyAlive catches the case tmux cannot: new-session succeeds even when systemd-run or claude dies
// immediately (no user bus, claude not on PATH). A dead agent must not be recorded as running.
func (l *Launcher) verifyAlive(name string) error {
	w := l.Wait
	if w == 0 {
		w = 1500 * time.Millisecond
	}
	time.Sleep(w)
	out, err := l.Run.Output("tmux", "list-panes", "-t", "="+name, "-F", "#{pane_dead}")
	if err != nil || strings.Contains(string(out), "1") {
		_, _ = l.Run.Output("tmux", "kill-session", "-t", "="+name)
		return errors.New("the agent exited right after starting (is claude installed and systemd-run available?)")
	}
	return nil
}

// DefaultOpenCodeModel is the free model used when a session is handed to OpenCode.
const DefaultOpenCodeModel = "opencode/deepseek-v4.1-flash-free"

// openCodeConfig is the per-launch OpenCode configuration: the chosen model, and xerm's own tool server, so the
// agent can read what other agents did in the same project (project_history, read_conversation).
func openCodeConfig(model string) string {
	cfg := map[string]any{"model": model}
	if self, err := os.Executable(); err == nil {
		cfg["mcp"] = map[string]any{"xerm": map[string]any{"type": "local", "command": []string{self, "mcp"}, "enabled": true}}
	}
	b, _ := json.Marshal(cfg)
	return string(b)
}
