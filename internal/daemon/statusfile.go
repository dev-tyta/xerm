package daemon

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/session"
	"xerm/internal/sysmon"
)

// TopBar is the small summary the desktop panel shows: the sessions running now (what needs you, what is
// working, what finished) and whether the account in use is close to its limit.
type TopBar struct {
	TS       float64      `json:"ts"`
	Counts   ipc.Counts   `json:"counts"`
	Sessions []TopSession `json:"sessions"` // running sessions, needs-you first, at most 10
	Account  *TopAccount  `json:"account,omitempty"`
	VPN      string       `json:"vpn,omitempty"` // the location while the VPN is on
}

// TopSession is one line in the panel menu.
type TopSession struct {
	SID       string `json:"sid"`
	Project   string `json:"project"`
	Status    string `json:"status"`
	Doing     string `json:"doing,omitempty"`
	Subagents int    `json:"subagents,omitempty"`
	AgeSec    int    `json:"age,omitempty"`
}

// TopAccount is the account new sessions start on and how much of its 5-hour limit is used.
type TopAccount struct {
	Name     string  `json:"name"`
	Pct      float64 `json:"five_hour_pct"`
	ResetsIn int64   `json:"resets_in"`
}

func topBar(rep ipc.Reply, active string) TopBar {
	tb := TopBar{TS: rep.TS, Counts: rep.Counts}
	if rep.VPN != nil && rep.VPN.State == "on" {
		tb.VPN = rep.VPN.Name
	}
	// every session that is running right now, needs-you first, then working, then finished/idle
	rank := map[session.Status]int{session.Waiting: 0, session.Working: 1, session.Done: 2, session.Idle: 3}
	var pick []session.View
	for _, v := range rep.Sessions {
		if v.Live || v.Status == session.Waiting || v.Status == session.Working {
			pick = append(pick, v)
		}
	}
	sort.SliceStable(pick, func(i, j int) bool {
		if rank[pick[i].Status] != rank[pick[j].Status] {
			return rank[pick[i].Status] < rank[pick[j].Status]
		}
		return pick[i].AgeSec < pick[j].AgeSec
	})
	if len(pick) > 10 {
		pick = pick[:10]
	}
	for _, v := range pick {
		doing := ""
		if v.Now != nil {
			doing = v.Now.Summary
		}
		tb.Sessions = append(tb.Sessions, TopSession{SID: v.SID, Project: v.Project, Status: string(v.Status), Doing: doing, Subagents: v.Subagents, AgeSec: v.AgeSec})
	}
	if u := rep.AccountUsage[active]; u != nil && u.Known {
		tb.Account = &TopAccount{Name: active, Pct: u.FiveHourPct, ResetsIn: u.FiveHourResetsIn}
	} else if rep.Usage != nil && rep.Usage.Known {
		tb.Account = &TopAccount{Name: active, Pct: rep.Usage.FiveHourPct, ResetsIn: rep.Usage.FiveHourResetsIn}
	}
	return tb
}

// writeStatusFile publishes the top-bar summary to StatusPath (a file in the runtime tmpfs, replaced
// atomically). It is rewritten when the content changes and at least every 10 s, so the panel can tell a
// stopped daemon from a quiet one.
func (d *Daemon) writeStatusFile(rep ipc.Reply, now time.Time) {
	if d.StatusPath == "" {
		return
	}
	active := ""
	if d.Accounts != nil {
		if a, ok := d.Accounts.ByID(d.Accounts.Active()); ok {
			active = a.Name
		}
	}
	tb := topBar(rep, active)
	probe := tb
	probe.TS = 0
	sig, _ := json.Marshal(probe)
	if bytes.Equal(sig, d.statusSig) && now.Sub(d.statusAt) < 10*time.Second {
		return
	}
	d.statusSig, d.statusAt = sig, now
	b, _ := json.Marshal(tb)
	if os.MkdirAll(filepath.Dir(d.StatusPath), 0o700) != nil {
		return
	}
	tmp := d.StatusPath + ".tmp"
	if os.WriteFile(tmp, b, 0o600) == nil {
		_ = os.Rename(tmp, d.StatusPath)
	}
}

// writeSysFile publishes the system snapshot (RAM, CPU, pressure, what is slowing the PC) for the panel's RAM
// applet. It was agentd's job; with agentd stopped the applet showed a frozen number.
func (d *Daemon) writeSysFile(s *sysmon.Snapshot) {
	if d.SysPath == "" {
		return
	}
	d.sysMu.Lock()
	d.sysMem = pushCap(d.sysMem, s.Mem.Pct, sysHistory)
	d.sysCPU = pushCap(d.sysCPU, s.CPUPct, sysHistory)
	out := struct {
		*sysmon.Snapshot
		History map[string][]int `json:"history"` // recent RAM % and CPU %, oldest first, one point per sample
	}{s, map[string][]int{"mem": append([]int(nil), d.sysMem...), "cpu": append([]int(nil), d.sysCPU...)}}
	d.sysMu.Unlock()
	b, err := json.Marshal(out)
	if err != nil {
		return
	}
	tmp := d.SysPath + ".tmp"
	if os.WriteFile(tmp, b, 0o600) == nil {
		_ = os.Rename(tmp, d.SysPath)
	}
}

// sysHistory is how many samples the panel graph keeps (one every 20 s: an hour).
const sysHistory = 180

func pushCap(s []int, v, max int) []int {
	s = append(s, v)
	if len(s) > max {
		s = s[len(s)-max:]
	}
	return s
}
