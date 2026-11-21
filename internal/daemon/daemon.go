// Package daemon runs the scan loop and serves the current state to the socket server.
package daemon

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"
	"xerm/internal/histindex"
	"xerm/internal/memory"
	"xerm/internal/opencode"

	"xerm/internal/accounts"
	"xerm/internal/approve"
	"xerm/internal/convo"
	"xerm/internal/handoff"
	"xerm/internal/hours"
	"xerm/internal/ipc"
	"xerm/internal/nettest"
	"xerm/internal/notify"
	"xerm/internal/panes"
	"xerm/internal/phoneweb"
	"xerm/internal/session"
	"xerm/internal/store"
	"xerm/internal/sysmon"
	"xerm/internal/tasks"
	"xerm/internal/usage"
	"xerm/internal/vpn"
	"xerm/internal/waka"
	"xerm/internal/wakabeat"
)

const sampleWindow = 6 * time.Hour

// Daemon implements ipc.Source.
type Daemon struct {
	Store *store.Store
	Sys   *sysmon.Sampler
	Beat  *wakabeat.Sender // reports agent working time to WakaTime (nil: off)
	VPN   *vpn.Manager     // location-switching exit for the browser (nil: not available)
	Net   *nettest.Tester  // speed test on demand (nil: not available)
	Hours float64
	// LiveDir holds the usage files written by `xerm tap`; empty disables usage tracking.
	LiveDir string
	// Thresholds for limit warnings; zero value means usage.DefaultThresholds().
	Thresholds usage.Thresholds
	// HandoffDir, when set with Notifier, receives a prepared handoff for every busy agent once per
	// limit window when usage crosses the warning threshold.
	HandoffDir string
	Notifier   notify.Notifier
	// OnScan, when set, is called after every scan with the fresh views (used for notifications).
	OnScan func(now time.Time, views []session.View)
	// Panes, Approvals and Run enable the window's operations (approve, send, inspect); nil disables them.
	Panes     *panes.Resolver
	Approvals *approve.Engine
	Cmd       panes.Runner
	// Tasks, Starter and TaskPolicy enable the task queue; Starter is only called for approved tasks.
	Tasks               *tasks.Store
	Starter             Starter
	TaskPolicy          tasks.Policy
	startMu             sync.Mutex
	ApproveSettingsPath string          // where the approve-all switch is remembered
	GraphRoots          func() []string // project folders to map (tests); default: working folders of recent sessions
	gstate              graphState
	// Maintenance, when set, runs at start and every 6 hours (log compaction, pruning).
	Maintenance  func(now time.Time)
	TapInstaller func(configDir string) error
	Index        *convo.Index
	indexBusy    atomic.Bool
	Accounts     *accounts.Store
	tbox         toolboxState
	ReapPath     string // idle-session setting; empty disables closing
	sysMu        sync.Mutex
	sysMem       []int
	sysCPU       []int
	SysPath      string           // system-monitor file for the RAM panel applet; empty disables it
	OpenCode     *opencode.Reader // OpenCode sessions shown beside Claude's (nil = off)
	mcp          mcpBoard
	browser      browserBroker
	started      time.Time
	History      *histindex.Index // every agent conversation on the machine (nil = off)
	Memory       *memory.Store    // notes shared by every agent (nil = off)
	digestPrev   map[string]session.Status
	StatusPath   string // top-bar summary file; empty disables it
	NotifyPath   string // which notifications are on (saved choice)
	PhoneWeb     *phoneweb.Server
	watchOnce    sync.Once
	PhoneCfgPath string
	PaneCacheTTL time.Duration // how long a resolved pane map is reused (0 = never)
	paneMu       sync.Mutex
	paneCache    map[string]panes.Pane
	paneAt       time.Time
	orphanList   []panes.Orphan
	orphanAt     time.Time
	orphanN      int
	subMu        sync.Mutex
	subCache     map[string]subCount
	statusSig    []byte
	statusAt     time.Time
	lastReap     time.Time
	wakaBusy     atomic.Bool
	failedUntil  map[string]time.Time
	FreeMB       func() int // available RAM, for the capacity line
	// Working hours (nil HoursStore disables), the settings file, an idle source and the optional WakaTime link.
	HoursStore *hours.Store
	HoursPath  string
	Idle       func() (time.Duration, bool)
	Waka       *waka.Client
	// WakaCredsPath/WakaCfgPath locate the stored credentials; WakaBase overrides the API root (tests).
	WakaCredsPath, WakaCfgPath, WakaBase string
	wakaMu                               sync.RWMutex
	lbAt                                 time.Time
	lbCache                              map[string]any

	mu          sync.Mutex
	reply       ipc.Reply
	ver         uint64
	sig         []byte
	samples     []usage.Sample
	acctSamples map[string][]usage.Sample

	preparedWindow int64
}

// prepareHandoffs writes handoffs for busy agents once per 5-hour window. Called without d.mu held.
func (d *Daemon) prepareHandoffs(now time.Time, views []session.View, u *usage.Summary) {
	if d.HandoffDir == "" || u == nil || !u.Known {
		return
	}
	window := u.FiveHourResetsAt
	if window == 0 { // reset time not reported: approximate one window as a fixed 5-hour bucket
		window = now.Unix()/(5*3600) + 1
	}
	if window == d.preparedWindow {
		return
	}
	warn := false
	for _, w := range u.Warnings {
		if w.Kind == "prepare-handoff" {
			warn = true
		}
	}
	if !warn {
		return
	}
	if err := os.MkdirAll(d.HandoffDir, 0o700); err != nil {
		return
	}
	n := 0
	for _, v := range views {
		if v.Status != session.Working && v.Status != session.Waiting {
			continue
		}
		doc := handoff.Build(v, handoff.Git(v.CWD), now)
		if os.WriteFile(filepath.Join(d.HandoffDir, filepath.Base(v.SID)+".md"), []byte(doc), 0o600) == nil {
			n++
		}
	}
	if n == 0 {
		return // nothing busy yet: try again on the next scan
	}
	d.preparedWindow = window
	if d.Notifier != nil {
		d.Notifier.Send(fmt.Sprintf("Usage at %.0f%%: handoffs ready", u.FiveHourPct),
			fmt.Sprintf("%d agent(s) have a handoff saved in %s", n, d.HandoffDir), "usage-handoff")
	}
}

// SampleCount reports how many usage samples are kept (for tests).
func (d *Daemon) SampleCount() int {
	d.mu.Lock()
	defer d.mu.Unlock()
	return len(d.samples)
}

// updateUsage records a sample and summarizes the live files. Called with d.mu held.
func (d *Daemon) updateUsage(now time.Time, views []session.View) (*usage.Summary, map[string]*usage.Summary) {
	if d.LiveDir == "" {
		return nil, nil
	}
	lives := usage.ReadLive(d.LiveDir)
	if len(lives) > 0 {
		newest := lives[0]
		for _, l := range lives[1:] {
			if l.UpdatedAt > newest.UpdatedAt {
				newest = l
			}
		}
		if n := len(d.samples); n == 0 || now.Unix()-d.samples[n-1].T >= 60 || d.samples[n-1].Pct != newest.FiveHourPct {
			d.samples = append(d.samples, usage.Sample{T: now.Unix(), Pct: newest.FiveHourPct})
		}
		cut := now.Add(-sampleWindow).Unix()
		for len(d.samples) > 0 && d.samples[0].T < cut {
			d.samples = d.samples[1:]
		}
	}
	th := d.Thresholds
	if th.PrepareAt == 0 {
		th = usage.DefaultThresholds()
	}
	s := usage.Summarize(lives, d.samples, th, now)
	byAcct := d.accountUsage(now, th, lives, views)
	if len(lives) > 0 {
		newest := lives[0]
		for _, l := range lives[1:] {
			if l.UpdatedAt > newest.UpdatedAt {
				newest = l
			}
		}
		s.Account = d.accountOfLive(newest, views)
	}
	return &s, byAcct
}

// Snapshot returns the latest reply and its version.
func (d *Daemon) Snapshot() (ipc.Reply, uint64) {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.reply, d.ver
}

// Tick scans once. When withSys is true it also samples the system.
func (d *Daemon) Tick(now time.Time, withSys bool) {
	hours := d.Hours
	if hours == 0 {
		hours = 12
	}
	d.refreshAccountRoots()
	views := d.Store.Scan(now, hours)
	if views == nil {
		views = []session.View{} // JSON [] not null, so clients can iterate
	}
	if d.OpenCode != nil {
		if oc := d.OpenCode.Views(now); len(oc) > 0 {
			views = append(views, oc...)
			sortViews(views)
		}
	}
	d.markLive(views) // before anything reads the statuses: a closed session is not "needs you"
	views = d.dropResumedFrom(views)
	views = d.addUnseen(views, now)
	if d.OnScan != nil {
		d.OnScan(now, views)
	}
	d.attachLive(views)
	d.Beat.Observe(views, now)
	d.mu.Lock()
	usageSummary, acctUsage := d.updateUsage(now, views)
	rep := ipc.Reply{TS: float64(now.UnixNano()) / 1e9, Counts: ipc.CountsOf(views), Sessions: views, Sys: d.reply.Sys,
		Usage: usageSummary, AccountUsage: acctUsage}
	rep.VPN = d.vpnState()
	if withSys && d.Sys != nil {
		s := d.Sys.Sample()
		rep.Sys = &s
		d.writeSysFile(&s)
	}
	d.reply = rep
	u := rep.Usage
	// Version changes only when the content (not the timestamp) changes.
	// Coarse on purpose: ages move every second and RAM figures wobble. A push (and the window's redraw) is
	// only worth it when something a person would notice changed.
	sigRep := rep
	sigRep.TS = 0
	sigRep.Sessions = append([]session.View(nil), rep.Sessions...)
	for i := range sigRep.Sessions {
		if a := sigRep.Sessions[i].AgeSec; a < 600 { // young sessions show seconds-ish; older ones whole minutes or hours
			sigRep.Sessions[i].AgeSec = a / 30
		} else {
			sigRep.Sessions[i].AgeSec = 20 + a/300
		}
		sigRep.Sessions[i].NowSecs /= 30
		sigRep.Sessions[i].MemMB = sigRep.Sessions[i].MemMB / 256 * 256 // resident memory wobbles by megabytes
		sigRep.Sessions[i].Activity = nil                               // the slot histogram shifts as time passes
	}
	if sigRep.Sys != nil {
		c := *sigRep.Sys
		c.TS = 0
		c.Mem.UsedMB = c.Mem.UsedMB / 256 * 256
		c.Mem.AvailMB, c.Mem.Pct = 0, c.Mem.Pct/2*2
		c.CPUPct = c.CPUPct / 50 * 50
		if c.Slow != nil { // the detail text carries live percentages
			sl := *c.Slow
			sl.Detail = ""
			c.Slow = &sl
		}
		c.PSI, c.TopMem, c.TopCPU = sysmon.PSI{}, nil, nil
		sigRep.Sys = &c
	}
	if sigRep.Usage != nil { // countdowns tick every second; a minute is plenty for a change worth pushing
		u := *sigRep.Usage
		u.FiveHourResetsIn, u.SevenDayResetsIn, u.ETASeconds, u.FiveHourResetsAt = u.FiveHourResetsIn/60, u.SevenDayResetsIn/3600, u.ETASeconds/60, 0
		u.RatePerHour = float64(int(u.RatePerHour))
		sigRep.Usage = &u
	}
	if len(sigRep.AccountUsage) > 0 {
		m := make(map[string]*usage.Summary, len(sigRep.AccountUsage))
		for k, v := range sigRep.AccountUsage {
			if v == nil {
				continue
			}
			c := *v
			c.FiveHourResetsIn, c.SevenDayResetsIn, c.ETASeconds, c.FiveHourResetsAt = c.FiveHourResetsIn/60, c.SevenDayResetsIn/3600, c.ETASeconds/60, 0
			c.RatePerHour = float64(int(c.RatePerHour))
			m[k] = &c
		}
		sigRep.AccountUsage = m
	}
	b, _ := json.Marshal(sigRep)
	if !bytes.Equal(b, d.sig) {
		d.sig = b
		d.ver++
	}
	d.mu.Unlock()
	d.writeStatusFile(rep, now)
	d.prepareHandoffs(now, views, u)
	d.taskTick(now, views)
	d.hoursTick(now, views)
	d.indexTick(now, views)
	d.reapTick(now, views)
	d.digestTick(views)
}

// Run ticks every 3 s (system sample every 20 s) until ctx is cancelled.
func (d *Daemon) Run(ctx context.Context) {
	d.started = time.Now()
	if d.Sys != nil {
		d.Sys.Sample() // prime CPU counters
	}
	var lastSys time.Time
	d.Tick(time.Now(), true)
	lastSys = time.Now()
	if d.Maintenance != nil {
		go d.Maintenance(time.Now())
	}
	var lastMaint = time.Now()
	t := time.NewTicker(3 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case now := <-t.C:
			withSys := now.Sub(lastSys) >= 20*time.Second // walking /proc for every process is the costliest fixed work; the system line need not move faster
			if withSys {
				lastSys = now
			}
			d.Tick(now, withSys)
			if d.Maintenance != nil && now.Sub(lastMaint) >= 6*time.Hour {
				lastMaint = now
				go d.Maintenance(now)
			}
		}
	}
}
