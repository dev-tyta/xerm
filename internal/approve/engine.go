package approve

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"
	"xerm/internal/maint"
)

// Tmux is the part of tmux the engine needs (a fake in tests).
type Tmux interface {
	Capture(target string) (string, error)
	SendKeys(target string, keys ...string) error
}

// ExecTmux drives the real tmux binary.
type ExecTmux struct{}

// Capture returns the visible pane text plus recent scrollback.
func (ExecTmux) Capture(target string) (string, error) {
	out, err := exec.Command("tmux", "capture-pane", "-p", "-t", target).Output()
	return string(out), err
}

// SendKeys sends keys to the pane.
func (ExecTmux) SendKeys(target string, keys ...string) error {
	return exec.Command("tmux", append([]string{"send-keys", "-t", target}, keys...)...).Run()
}

// Request asks the engine to approve the prompt currently shown in a pane.
type Request struct {
	Target        string // tmux session/pane
	Agent         string
	Project       string // the agent's working directory
	ExpectCommand string // the command the user saw and agreed to
	Mode          string // "single" (user confirmed this one) or "bulk" (approve all)
}

// Result reports what happened. Sent is true only when a key was actually sent.
type Result struct {
	Sent   bool
	Reason string
	Class  Class
	Prompt Prompt
}

// Inspection describes the prompt on screen without acting on it.
type Inspection struct {
	OK     bool
	Prompt Prompt
	Class  Class
	Reason string
}

// Engine answers permission prompts under the safety rails.
type Engine struct {
	Tmux      Tmux
	LogPath   string // append-only JSONL of every approval
	AllowBulk bool
	Now       func() time.Time

	mu    sync.Mutex
	logMu sync.Mutex // one writer at a time on the approval log, including its trimming
	locks map[string]*sync.Mutex
}

// BulkAllowed reports whether "approve all" is switched on.
func (e *Engine) BulkAllowed() bool {
	e.mu.Lock()
	defer e.mu.Unlock()
	return e.AllowBulk
}

// SetBulk switches "approve all" on or off.
func (e *Engine) SetBulk(on bool) {
	e.mu.Lock()
	e.AllowBulk = on
	e.mu.Unlock()
}

// lock serialises approvals per target so a double click cannot send the key twice.
func (e *Engine) lock(target string) *sync.Mutex {
	e.mu.Lock()
	defer e.mu.Unlock()
	if e.locks == nil {
		e.locks = map[string]*sync.Mutex{}
	}
	if e.locks[target] == nil {
		e.locks[target] = &sync.Mutex{}
	}
	return e.locks[target]
}

// Inspect reads the pane and classifies the prompt. It never sends keys.
func (e *Engine) Inspect(target, project string) (Inspection, error) {
	text, err := e.Tmux.Capture(target)
	if err != nil {
		return Inspection{}, err
	}
	p, ok := Parse(text)
	if !ok {
		return Inspection{}, nil
	}
	c, why := Classify(p, project)
	return Inspection{OK: true, Prompt: p, Class: c, Reason: why}, nil
}

type logLine struct {
	TS      string `json:"ts"`
	Agent   string `json:"agent"`
	Project string `json:"project"`
	Command string `json:"command"`
	Mode    string `json:"mode"`
	Class   string `json:"class"`
	Event   string `json:"event,omitempty"`
}

func (e *Engine) appendLog(l logLine) error {
	if e.LogPath == "" {
		return errors.New("no approval log configured")
	}
	e.logMu.Lock()
	defer e.logMu.Unlock()
	if err := os.MkdirAll(filepath.Dir(e.LogPath), 0o700); err != nil {
		return err
	}
	f, err := os.OpenFile(e.LogPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	defer f.Close()
	b, _ := json.Marshal(l)
	_, err = f.Write(append(b, '\n'))
	return err
}

// Approve re-reads the pane, checks that the prompt is still the one the user agreed to, applies the
// rails, logs the approval and only then sends the "yes" key.
func (e *Engine) Approve(r Request) (Result, error) {
	if r.Mode != "single" && r.Mode != "bulk" {
		return Result{Reason: "mode must be single or bulk"}, nil
	}
	if strings.TrimSpace(r.ExpectCommand) == "" {
		return Result{Reason: "nothing to approve: the prompt shows no command"}, nil
	}
	l := e.lock(r.Target)
	l.Lock()
	defer l.Unlock()
	if r.Mode == "bulk" && !e.BulkAllowed() {
		return Result{Reason: "bulk approval is disabled in settings"}, nil
	}
	text, err := e.Tmux.Capture(r.Target)
	if err != nil {
		return Result{Reason: "could not read the pane"}, err
	}
	p, ok := Parse(text)
	if !ok {
		return Result{Reason: "no permission prompt on screen"}, nil
	}
	if p.Command != r.ExpectCommand {
		return Result{Reason: "the prompt changed since you looked", Prompt: p}, nil
	}
	class, why := Classify(p, r.Project)
	if r.Mode == "bulk" && class == Destructive {
		return Result{Reason: fmt.Sprintf("destructive (%s): approve it individually", why), Class: class, Prompt: p}, nil
	}
	now := time.Now
	if e.Now != nil {
		now = e.Now
	}
	line := logLine{TS: now().UTC().Format(time.RFC3339), Agent: r.Agent, Project: r.Project, Command: p.Command, Mode: r.Mode, Class: class.String()}
	if err := e.appendLog(line); err != nil {
		return Result{Reason: "could not write the approval log, nothing sent", Class: class, Prompt: p}, err
	}
	if err := e.Tmux.SendKeys(r.Target, p.YesKey); err != nil {
		line.Event = "send_failed"
		_ = e.appendLog(line)
		return Result{Reason: "could not send the key", Class: class, Prompt: p}, err
	}
	return Result{Sent: true, Class: class, Prompt: p}, nil
}

// TrimLog keeps the approval log from growing: past maxBytes only the newest keep lines stay. It holds the
// same lock as the writer, so an approval logged at that moment is never lost.
func (e *Engine) TrimLog(maxBytes int64, keep int) error {
	if e.LogPath == "" {
		return nil
	}
	e.logMu.Lock()
	defer e.logMu.Unlock()
	return maint.TrimLines(e.LogPath, maxBytes, keep)
}
