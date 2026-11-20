// Package wakabeat reports the time agents spend working to WakaTime, straight from xerm (no editor needed), by
// running the official wakatime-cli once per active project every couple of minutes.
package wakabeat

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"time"

	"xerm/internal/session"
)

// Interval is the least time between two heartbeats for one project (WakaTime plugins use two minutes).
const Interval = 2 * time.Minute

// Sender sends heartbeats. Run is the command runner (exec in production, a fake in tests).
type Sender struct {
	CLI       string
	StatePath string // file holding the on/off choice from the settings window (missing: on)
	Run       func(name string, args ...string) error
	last      map[string]time.Time
	mu        sync.Mutex
}

// Find returns the wakatime-cli path, or "" when WakaTime is not installed or reporting is switched off
// (XERM_WAKATIME=off).
func Find() string {
	if os.Getenv("XERM_WAKATIME") == "off" {
		return ""
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return ""
	}
	for _, p := range []string{filepath.Join(home, ".wakatime", "wakatime-cli"), filepath.Join(home, ".wakatime", "wakatime-cli-linux-amd64")} {
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			return p
		}
	}
	if p, err := exec.LookPath("wakatime-cli"); err == nil {
		return p
	}
	return ""
}

// New returns a Sender for the installed wakatime-cli, or nil when there is none.
func New() *Sender {
	cli := Find()
	if cli == "" {
		return nil
	}
	return &Sender{CLI: cli, Run: func(name string, args ...string) error { return exec.Command(name, args...).Run() }}
}

// Enabled reports whether reporting is on: XERM_WAKATIME=off wins, then the saved choice, default on.
func (s *Sender) Enabled() bool {
	if os.Getenv("XERM_WAKATIME") == "off" {
		return false
	}
	if s == nil || s.StatePath == "" {
		return true
	}
	b, err := os.ReadFile(s.StatePath)
	if err != nil {
		return true
	}
	var st struct {
		Enabled bool `json:"enabled"`
	}
	return json.Unmarshal(b, &st) != nil || st.Enabled
}

// SetEnabled saves the choice.
func (s *Sender) SetEnabled(on bool) error {
	if s == nil || s.StatePath == "" {
		return errors.New("WakaTime is not installed")
	}
	b, _ := json.Marshal(map[string]bool{"enabled": on})
	return os.WriteFile(s.StatePath, b, 0o600)
}

// Observe sends a heartbeat for each project that has an agent working right now, at most once per Interval.
func (s *Sender) Observe(views []session.View, now time.Time) {
	if s == nil || !s.Enabled() {
		return
	}
	s.mu.Lock()
	if s.last == nil {
		s.last = map[string]time.Time{}
	}
	var todo []session.View
	for _, v := range views {
		if v.Status != session.Working || v.Project == "" || v.CWD == "" {
			continue
		}
		if t, ok := s.last[v.CWD]; ok && now.Sub(t) < Interval {
			continue
		}
		s.last[v.CWD] = now
		todo = append(todo, v)
	}
	s.mu.Unlock()
	for _, v := range todo {
		v := v
		go func() {
			_ = s.Run(s.CLI, "--entity", v.Project, "--entity-type", "app", "--category", "ai coding", "--project", v.Project,
				"--plugin", "xerm/0.1 xerm-wakatime/0.1", "--write", "--time", itoa(now.Unix()))
		}()
	}
}

func itoa(n int64) string {
	b := [20]byte{}
	i := len(b)
	neg := n < 0
	if neg {
		n = -n
	}
	for n > 0 || i == len(b) {
		i--
		b[i] = byte('0' + n%10)
		n /= 10
	}
	if neg {
		i--
		b[i] = '-'
	}
	return string(b[i:])
}
