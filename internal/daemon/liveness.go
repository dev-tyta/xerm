package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	"xerm/internal/session"
)

type liveProc struct {
	PID     int
	RSSMB   int
	CWD     string
	Updated int64 // unix seconds of the session file's last update
	Busy    bool
}

// liveProcs finds the running claude processes by their session files (<pid>.json in each account's
// sessions folder). A file counts only when its process exists, is called claude and has the start time
// recorded in the file (so a recycled pid is not mistaken for the session). ok is false when no session
// file could be read at all (an older claude, or none running): then nothing is concluded from absence.
func (d *Daemon) liveProcs() (map[string]liveProc, bool) {
	if d.Panes == nil {
		return nil, false
	}
	root := d.Panes.ProcRoot
	if root == "" {
		root = "/proc"
	}
	out := map[string]liveProc{}
	seen := false
	for _, dir := range d.Panes.SessionDirs() {
		files, _ := filepath.Glob(filepath.Join(dir, "*.json"))
		for _, f := range files {
			var sf struct {
				PID       int    `json:"pid"`
				SessionID string `json:"sessionId"`
				ProcStart string `json:"procStart"`
				CWD       string `json:"cwd"`
				UpdatedAt int64  `json:"updatedAt"`
				StartedAt int64  `json:"startedAt"`
				Status    string `json:"status"`
			}
			b, err := os.ReadFile(f)
			if err != nil || json.Unmarshal(b, &sf) != nil || sf.PID <= 0 || sf.SessionID == "" {
				continue
			}
			seen = true
			pd := filepath.Join(root, strconv.Itoa(sf.PID))
			if strings.TrimSpace(string(readSmall(filepath.Join(pd, "comm")))) != "claude" {
				continue
			}
			if sf.ProcStart != "" && procStart(pd) != sf.ProcStart {
				continue
			}
			up := sf.UpdatedAt
			if up == 0 {
				up = sf.StartedAt
			}
			out[sf.SessionID] = liveProc{PID: sf.PID, RSSMB: rssMB(pd), CWD: sf.CWD, Updated: up / 1000, Busy: sf.Status == "busy" || sf.Status == "working"}
		}
	}
	return out, seen
}

func readSmall(p string) []byte {
	b, _ := os.ReadFile(p)
	return b
}

// procStart is the start time (clock ticks since boot) from /proc/<pid>/stat, "" when unreadable.
func procStart(pd string) string {
	s := string(readSmall(filepath.Join(pd, "stat")))
	i := strings.LastIndex(s, ")")
	if i < 0 {
		return ""
	}
	f := strings.Fields(s[i+1:])
	if len(f) < 20 {
		return ""
	}
	return f[19]
}

func rssMB(pd string) int {
	for _, l := range strings.Split(string(readSmall(filepath.Join(pd, "status"))), "\n") {
		if v, ok := strings.CutPrefix(l, "VmRSS:"); ok {
			if f := strings.Fields(v); len(f) > 0 {
				kb, _ := strconv.Atoi(f[0])
				return kb / 1024
			}
		}
	}
	return 0
}

// markLive records which sessions have a running process and ends the ones that claim to be working or
// waiting but have none: a closed session must not keep showing "needs you".
func (d *Daemon) markLive(views []session.View) {
	live, ok := d.liveProcs()
	for i := range views {
		v := &views[i]
		if v.Agent != "claude" {
			continue
		}
		if p, found := live[v.SID]; found {
			v.Live, v.MemMB = true, p.RSSMB
		} else if ok && (v.Status == session.Working || v.Status == session.Waiting) {
			v.Status, v.Now = session.Done, nil
		}
	}
}

// addUnseen adds a line for every running claude that has no transcript on the board: one that was never
// given a prompt, one quiet for longer than the scan window, or a pane xerm cannot identify. Each holds
// memory, so each must be visible and closable. Orphan panes get the id "pane:<tmux pane id>".
func (d *Daemon) addUnseen(views []session.View, now time.Time) []session.View {
	live, ok := d.liveProcs()
	if !ok && d.Panes == nil {
		return views
	}
	have := map[string]bool{}
	for _, v := range views {
		have[v.SID] = true
	}
	var sids []string
	for sid := range live {
		if !have[sid] {
			sids = append(sids, sid)
		}
	}
	sort.Strings(sids)
	for _, sid := range sids {
		p := live[sid]
		age := int(now.Unix() - p.Updated)
		if age < 0 || p.Updated == 0 {
			age = 0
		}
		st := session.Idle
		if p.Busy {
			st = session.Working
		}
		views = append(views, session.View{SID: sid, Agent: "claude", Project: filepath.Base(p.CWD), CWD: p.CWD, Title: "No transcript yet",
			Status: st, AgeSec: age, Live: true, MemMB: p.RSSMB, LastTS: p.Updated, FirstTS: p.Updated})
	}
	if d.Panes != nil {
		root := d.Panes.ProcRoot
		if root == "" {
			root = "/proc"
		}
		for _, o := range d.Panes.Orphans(views) {
			pd := filepath.Join(root, strconv.Itoa(o.PID))
			age := 0
			if fi, err := os.Stat(pd); err == nil {
				age = int(now.Sub(fi.ModTime()).Seconds())
			}
			views = append(views, session.View{SID: "pane:" + o.PaneID, Agent: "claude", Project: filepath.Base(o.CWD), CWD: o.CWD, Title: "Not started: waiting at its first screen",
				Status: session.Idle, AgeSec: age, Live: true, MemMB: rssMB(pd)})
		}
	}
	return views
}
