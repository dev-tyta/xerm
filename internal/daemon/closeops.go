package daemon

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"

	"xerm/internal/panes"
	"xerm/internal/session"
	"xerm/internal/tasks"
)

const (
	defaultReapMinutes = 120
	reapEvery          = 30 * time.Second
)

// closeOp serves session.close, session.idle and reap.setting.
func (d *Daemon) closeOp(op string, raw json.RawMessage) (any, error) {
	switch op {
	case "session.close":
		var a struct {
			SID   string `json:"sid"`
			Force bool   `json:"force"`
		}
		if err := json.Unmarshal(raw, &a); err != nil || a.SID == "" {
			return nil, errors.New("sid is required")
		}
		return d.closeSession(a.SID, a.Force, "manual")
	case "session.idle":
		list := d.idleCandidates(d.views(), 0)
		total := 0
		for _, c := range list {
			total += c.MemMB
		}
		return map[string]any{"sessions": nonNil(list), "mem_mb": total}, nil
	}
	// reap.setting
	var a struct {
		Minutes *int `json:"idle_minutes"`
	}
	if len(raw) > 0 && string(raw) != "null" && json.Unmarshal(raw, &a) != nil {
		return nil, errors.New("bad arguments")
	}
	if a.Minutes != nil {
		m := *a.Minutes
		if m != 0 && (m < 5 || m > 1440) {
			return nil, errors.New("idle_minutes must be 0 (off) or between 5 and 1440")
		}
		b, _ := json.Marshal(map[string]int{"idle_minutes": m})
		if d.ReapPath == "" {
			return nil, errors.New("settings are not enabled")
		}
		if err := os.MkdirAll(filepath.Dir(d.ReapPath), 0o700); err != nil {
			return nil, err
		}
		if err := os.WriteFile(d.ReapPath, b, 0o600); err != nil {
			return nil, err
		}
	}
	return map[string]int{"idle_minutes": d.reapMinutes()}, nil
}

func (d *Daemon) reapMinutes() int {
	if b, err := os.ReadFile(d.ReapPath); err == nil {
		var s struct {
			Minutes int `json:"idle_minutes"`
		}
		if json.Unmarshal(b, &s) == nil {
			return s.Minutes
		}
	}
	return defaultReapMinutes
}

// Idle is a running session that has finished its turn and could be closed to free its memory.
type Idle struct {
	SID     string `json:"sid"`
	Project string `json:"project"`
	MemMB   int    `json:"mem_mb"`
	IdleMin int    `json:"idle_min"`
}

// idleCandidates are live, finished (done or idle), tmux-managed sessions that nobody is attached to and
// that are not the session of a running task, idle for at least minAge seconds. A session that is working,
// waiting for you, or open in a terminal is never a candidate.
func (d *Daemon) idleCandidates(views []session.View, minAgeSec int) []Idle {
	var running map[string]bool
	if d.Tasks != nil {
		running = map[string]bool{}
		if list, _, err := d.Tasks.Load(); err == nil {
			for _, t := range list {
				if t.State == tasks.Running && t.SessionID != "" {
					running[t.SessionID] = true
				}
			}
		}
	}
	var out []Idle
	var pm map[string]panes.Pane
	for _, v := range views {
		if !v.Live || (v.Agent != "claude" && v.Agent != "opencode") || (v.Status != session.Done && v.Status != session.Idle) || v.AgeSec < minAgeSec || running[v.SID] {
			continue
		}
		if pm == nil {
			pm = d.paneMap()
		}
		p, ok := pm[v.SID]
		if id, isPane := strings.CutPrefix(v.SID, "pane:"); isPane {
			p, ok = panes.Pane{Tmux: "pane", ID: id}, true
		}
		if !ok || p.Tmux == "" {
			continue
		}
		if o, err := d.Cmd.Output("tmux", "display-message", "-p", "-t", p.Target(), "#{session_attached}"); err != nil || strings.TrimSpace(string(o)) != "0" {
			continue
		}
		out = append(out, Idle{SID: v.SID, Project: v.Project, MemMB: v.MemMB, IdleMin: v.AgeSec / 60})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].MemMB > out[j].MemMB })
	return out
}

// closeSession ends a running session: it kills its tmux pane when xerm manages it, otherwise stops the
// claude process itself. A working session needs force.
func (d *Daemon) closeSession(sid string, force bool, why string) (any, error) {
	if id, ok := strings.CutPrefix(sid, "pane:"); ok { // a claude pane xerm could not match to a session
		for _, o := range d.Panes.Orphans(d.views()) {
			if o.PaneID == id {
				if _, err := d.Cmd.Output("tmux", "kill-pane", "-t", o.PaneID); err != nil {
					return nil, fmt.Errorf("could not close the tmux pane: %w", err)
				}
				d.logReaped(sid, filepath.Base(o.CWD), 0, 0, why)
				return map[string]bool{"closed": true}, nil
			}
		}
		return nil, errors.New("this session is not running")
	}
	var v session.View
	found := false
	for _, x := range d.views() {
		if x.SID == sid {
			v, found = x, true
		}
	}
	if !found {
		return nil, errors.New("unknown session")
	}
	if !v.Live {
		return nil, errors.New("this session is not running")
	}
	if v.Status == session.Working && !force {
		if v.Subagents > 0 {
			return nil, fmt.Errorf("this session has %d background agent(s) still running: confirm to stop them", v.Subagents)
		}
		return nil, errors.New("this session is working: confirm to stop it")
	}
	if p, ok := d.paneMap()[sid]; ok && p.Tmux != "" {
		if _, err := d.Cmd.Output("tmux", "kill-pane", "-t", p.Target()); err != nil {
			return nil, fmt.Errorf("could not close the tmux pane: %w", err)
		}
	} else {
		live, _ := d.liveProcs()
		lp, ok := live[sid]
		if !ok {
			return nil, errors.New("this session is not running")
		}
		if err := syscall.Kill(lp.PID, syscall.SIGTERM); err != nil {
			return nil, fmt.Errorf("could not stop the process: %w", err)
		}
	}
	d.logReaped(sid, v.Project, v.AgeSec/60, v.MemMB, why)
	return map[string]bool{"closed": true}, nil
}

func (d *Daemon) logReaped(sid, project string, idleMin, memMB int, why string) {
	if d.ReapPath == "" {
		return
	}
	b, _ := json.Marshal(map[string]any{"ts": time.Now().UTC().Format(time.RFC3339), "sid": sid, "project": project, "idle_min": idleMin, "mem_mb": memMB, "why": why})
	f, err := os.OpenFile(filepath.Join(filepath.Dir(d.ReapPath), "reaped.jsonl"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return
	}
	defer f.Close()
	_, _ = f.Write(append(b, '\n'))
}

// reapTick closes one idle session per run once it has been idle longer than the setting (default 2 h,
// 0 = off). Only candidates qualify, so nothing that works, waits for you or is open in a terminal is touched.
func (d *Daemon) reapTick(now time.Time, views []session.View) {
	if d.ReapPath == "" || now.Sub(d.lastReap) < reapEvery {
		return
	}
	d.lastReap = now
	m := d.reapMinutes()
	if m <= 0 {
		return
	}
	if c := d.idleCandidates(views, m*60); len(c) > 0 {
		_, _ = d.closeSession(c[0].SID, false, "idle")
	}
}
