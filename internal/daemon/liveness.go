package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
	"xerm/internal/panes"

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
	now := time.Now()
	live, ok := d.liveProcs()
	d.markOpenCodeLive(views)
	for i := range views {
		v := &views[i]
		if v.Agent != "claude" {
			continue
		}
		if p, found := live[v.SID]; found {
			v.Live, v.MemMB = true, p.RSSMB
			// A session resumed from another folder works there now: show that folder, not the one it started in.
			if filepath.IsAbs(p.CWD) && p.CWD != v.CWD {
				v.CWD, v.Project = p.CWD, filepath.Base(p.CWD)
			}
			// The main turn can be over while background agents are still working: that is not "done".
			if v.Subagents = d.runningSubagents(v.SID, now); v.Subagents > 0 && (v.Status == session.Done || v.Status == session.Idle) {
				v.Status = session.Working
			}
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
		if d.PaneCacheTTL > 0 && !d.orphanAt.IsZero() && now.Sub(d.orphanAt) < orphanEvery && d.orphanN == len(views) {
			return d.appendOrphans(views, d.orphanList, now)
		}
		list := d.Panes.Orphans(views)
		d.orphanList, d.orphanAt, d.orphanN = list, now, len(views) // a changed session count means panes were matched or ended
		return d.appendOrphans(views, list, now)
	}
	return views
}

// orphanEvery is how long the list of unmatched claude panes is reused: finding it means asking tmux and
// walking /proc for every pane, and it changes only when someone opens or closes a terminal.
const orphanEvery = 9 * time.Second

func (d *Daemon) appendOrphans(views []session.View, orphans []panes.Orphan, now time.Time) []session.View {
	if d.Panes != nil {
		root := d.Panes.ProcRoot
		if root == "" {
			root = "/proc"
		}
		for _, o := range orphans {
			pd := filepath.Join(root, strconv.Itoa(o.PID))
			age := 0
			if fi, err := os.Stat(pd); err == nil {
				age = int(now.Sub(fi.ModTime()).Seconds())
			}
			views = append(views, session.View{SID: "pane:" + o.PaneID, Agent: orDefault(o.Kind, "claude"), Project: filepath.Base(o.CWD), CWD: o.CWD, Title: "Not started: waiting at its first screen",
				Status: session.Idle, AgeSec: age, Live: true, MemMB: rssMB(pd)})
		}
	}
	return views
}

// subagentGrace is how long a background agent may stay silent (a long test run, a slow tool) and still count
// as running. An unfinished agent older than this was abandoned (its session was killed).
const subagentGrace = 15 * time.Minute

// runningSubagents counts a session's background agents that have not finished: their folder is
// <transcript>/subagents, each agent has a .meta.json that says "finished": true once it is done.
func (d *Daemon) runningSubagents(sid string, now time.Time) int {
	if d.Store == nil {
		return 0
	}
	d.subMu.Lock()
	c, hit := d.subCache[sid]
	d.subMu.Unlock()
	if hit && now.Sub(c.at) < subagentEvery {
		return c.n
	}
	n := d.countSubagents(sid, now)
	d.subMu.Lock()
	if d.subCache == nil || len(d.subCache) > 200 {
		d.subCache = map[string]subCount{}
	}
	d.subCache[sid] = subCount{n, now}
	d.subMu.Unlock()
	return n
}

// subagentEvery is how often a session's sub-agent folder is re-read (it needs a glob over every project).
const subagentEvery = 9 * time.Second

type subCount struct {
	n  int
	at time.Time
}

func (d *Daemon) countSubagents(sid string, now time.Time) int {
	tp, _, ok := d.Store.TranscriptPath(sid)
	if !ok {
		return 0
	}
	dir := strings.TrimSuffix(tp, ".jsonl") + "/subagents"
	metas, _ := filepath.Glob(filepath.Join(dir, "agent-*.meta.json"))
	n := 0
	for _, m := range metas {
		var meta struct {
			Finished bool `json:"finished"`
		}
		if b, err := os.ReadFile(m); err != nil || json.Unmarshal(b, &meta) != nil || meta.Finished {
			continue
		}
		fi, err := os.Stat(strings.TrimSuffix(m, ".meta.json") + ".jsonl")
		if err != nil || now.Sub(fi.ModTime()) > subagentGrace {
			continue
		}
		n++
	}
	return n
}

// markOpenCodeLive marks the OpenCode sessions that have a terminal open (their client process in a tmux pane)
// and the memory it holds. A session whose terminal is closed can still be busy: OpenCode's background
// service keeps running it, so the database status is kept as it is.
func (d *Daemon) markOpenCodeLive(views []session.View) {
	any := false
	for _, v := range views {
		if v.Agent == "opencode" {
			any = true
		}
	}
	if !any || d.Panes == nil {
		return
	}
	pm := d.resolvePanes(views)
	root := d.Panes.ProcRoot
	if root == "" {
		root = "/proc"
	}
	for i := range views {
		v := &views[i]
		if v.Agent != "opencode" {
			continue
		}
		if p, ok := pm[v.SID]; ok && p.Tmux != "" {
			v.Live = true
			if p.PID > 0 {
				v.MemMB = rssMB(filepath.Join(root, strconv.Itoa(p.PID)))
			}
		}
	}
}

// sortViews orders the board: needs you, working, finished, idle; newest first inside each group.
func sortViews(views []session.View) {
	rank := map[session.Status]int{session.Waiting: 0, session.Working: 1, session.Done: 2, session.Idle: 3}
	sort.SliceStable(views, func(i, j int) bool {
		if rank[views[i].Status] != rank[views[j].Status] {
			return rank[views[i].Status] < rank[views[j].Status]
		}
		return views[i].AgeSec < views[j].AgeSec
	})
}

func orDefault(s, d string) string {
	if s == "" {
		return d
	}
	return s
}
