package main

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"runtime/pprof"
	"strings"
	"syscall"
	"time"
	"xerm/internal/histindex"
	"xerm/internal/memory"
	"xerm/internal/nettest"
	"xerm/internal/opencode"
	"xerm/internal/vpn"
	"xerm/internal/wakabeat"

	"xerm/internal/accounts"
	"xerm/internal/approve"
	"xerm/internal/convo"
	"xerm/internal/daemon"
	"xerm/internal/hours"
	"xerm/internal/ipc"
	"xerm/internal/launcher"
	"xerm/internal/maint"
	"xerm/internal/notify"
	"xerm/internal/panes"
	"xerm/internal/phoneweb"
	"xerm/internal/session"
	"xerm/internal/store"
	"xerm/internal/sysmon"
	"xerm/internal/tasks"
)

func init() { commands["daemon"] = daemonCmd }

func daemonCmd(args []string, out, errw io.Writer) int {
	home, _ := os.UserHomeDir()
	projects := os.Getenv("XERM_PROJECTS")
	if projects == "" {
		projects = filepath.Join(home, ".claude", "projects")
	}
	dropins := os.Getenv("XERM_DROPINS")
	if dropins == "" {
		dropins = filepath.Join(home, ".agent-tracker")
	}
	if c, err := ipc.Dial(ipc.DefaultSocket()); err == nil { // another daemon owns the socket: do nothing at all
		c.Close()
		fmt.Fprintln(errw, "xerm daemon is already running")
		return 3 // the service unit does not restart on 3, so a hand-started daemon causes no restart loop
	}
	d := &daemon.Daemon{Store: store.New(projects, dropins), Sys: sysmon.New(), Hours: 12,
		LiveDir: filepath.Join(dataDir(), "live"), HandoffDir: filepath.Join(dataDir(), "handoffs"),
		Notifier: notify.Multi{notify.Exec{Prefix: envOr("XERM_NAME", "xerm")}, &notify.Phone{ConfigPath: filepath.Join(dataDir(), "phone.json")}}}
	d.Panes = panes.New()
	d.Cmd = d.Panes.Run
	d.Approvals = &approve.Engine{Tmux: approve.ExecTmux{}, LogPath: filepath.Join(dataDir(), "approvals.jsonl"), AllowBulk: os.Getenv("XERM_BULK_APPROVE") == "1"} // bulk approval stays off until it has a confirm view
	d.Tasks = &tasks.Store{Path: filepath.Join(dataDir(), "tasks.jsonl")}
	d.FreeMB = freeMB
	d.TapInstaller = installTapFor
	d.ReapPath = filepath.Join(dataDir(), "reap.json")
	d.PaneCacheTTL = 2 * time.Second
	d.OpenCode = &opencode.Reader{}
	d.History = &histindex.Index{Cache: filepath.Join(dataDir(), "history-index.json")}
	d.Memory = &memory.Store{Dir: filepath.Join(dataDir(), "memory")}
	d.Store.GlobEvery = 8 * time.Second
	d.NotifyPath = filepath.Join(dataDir(), "notify.json")
	d.PhoneCfgPath = filepath.Join(dataDir(), "phoneweb.json")
	d.PhoneWeb = &phoneweb.Server{B: d, StatePath: filepath.Join(dataDir(), "phone-devices.json"), AuditPath: filepath.Join(dataDir(), "phone-audit.jsonl")}
	if err := d.StartPhoneWeb(); err != nil {
		fmt.Fprintln(errw, "phone page:", err)
	}
	d.SysPath = filepath.Join(envOr("XDG_RUNTIME_DIR", os.TempDir()), "xerm-sysmon.json")
	d.StatusPath = filepath.Join(envOr("XDG_RUNTIME_DIR", os.TempDir()), "xerm-status.json")
	d.Maintenance = func(now time.Time) {
		d.Accounts.SyncShared() // also covers an account added or a skill folder created later
		_ = d.HoursStore.Compact(now, 60)
		d.Memory.Compact()
		d.History.Refresh(histindex.DefaultSources(home)) // all conversations on the machine, only changed files re-read
		_ = d.Tasks.Compact(now, 30)
		_ = d.Approvals.TrimLog(1<<20, 2000)
		maint.PruneOld(filepath.Join(dataDir(), "live", "*.json"), 14*24*time.Hour)
		maint.PruneOld(filepath.Join(dataDir(), "handoffs", "*"), 30*24*time.Hour)
		for _, a := range d.Accounts.List() { // every settings edit leaves a backup; keep the newest three
			maint.KeepNewest(filepath.Join(a.Dir, "settings.json.bak-xerm-*"), 3)
		}
	}
	d.Index = convo.NewIndex()
	d.Accounts = &accounts.Store{Path: filepath.Join(dataDir(), "accounts.json"), Home: home}
	d.Accounts.SyncShared() // every login sees the same skills, plugins and settings
	d.Panes.ExtraSessionsDirs = func() []string {
		var out []string
		for _, a := range d.Accounts.List() {
			out = append(out, filepath.Join(a.Dir, "sessions"))
		}
		return out
	}
	d.Net = &nettest.Tester{}
	d.VPN = vpn.New(filepath.Join(dataDir(), "vpn"))
	d.Beat = wakabeat.New()
	if d.Beat != nil {
		d.Beat.StatePath = filepath.Join(dataDir(), "waka-report.json")
	}
	d.Starter = &launcher.Launcher{Run: d.Cmd, Registry: filepath.Join(dataDir(), "panes.json"), FreeMB: func() int { return freeMB() - d.ReservedMB(time.Now()) }, FloorMB: 400}
	d.TaskPolicy = taskPolicy(os.Getenv("XERM_AUTOSTART_HOURS"))
	d.HoursStore = &hours.Store{Path: filepath.Join(dataDir(), "hours.jsonl")}
	d.HoursPath = filepath.Join(dataDir(), "hours.json")
	d.Idle = hours.XPrintIdle
	d.WakaCredsPath = filepath.Join(dataDir(), "waka.json")
	d.WakaCfgPath = filepath.Join(home, ".wakatime.cfg")
	d.ReloadWaka()
	d.ApproveSettingsPath = filepath.Join(dataDir(), "approve.json")
	if _, err := os.Stat(d.ApproveSettingsPath); err == nil {
		daemon.LoadApproveSettings(d.ApproveSettingsPath, d.Approvals) // the UI switch wins over the env default
	}
	configureDaemon(d, home)
	go backfillHours(d)

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	if pf := os.Getenv("XERM_CPUPROFILE"); pf != "" { // developer aid: write a CPU profile until the daemon stops
		if f, err := os.Create(pf); err == nil {
			_ = pprof.StartCPUProfile(f)
			defer func() {
				pprof.StopCPUProfile()
				f.Close()
				if hf, err := os.Create(pf + ".heap"); err == nil {
					runtime.GC()
					_ = pprof.WriteHeapProfile(hf)
					hf.Close()
				}
			}()
		}
	}
	go d.Run(ctx)
	go releaseMemory(ctx)
	fmt.Fprintln(out, "xerm daemon listening on", ipc.DefaultSocket())
	if err := ipc.Serve(ctx, ipc.DefaultSocket(), d); err != nil {
		fmt.Fprintln(errw, "xerm daemon:", err)
		return 1
	}
	return 0
}

// configureDaemon wires notifications. Which ones fire is read on every scan from the saved choice (the
// settings window changes it live); XERM_NOTIFY=0 still turns them all off when nothing has been saved.
var configureDaemon = func(d *daemon.Daemon, home string) {
	n := notify.Multi{notify.Exec{Prefix: envOr("XERM_NAME", "xerm")}, &notify.Phone{ConfigPath: filepath.Join(dataDir(), "phone.json")}}
	var prev map[string]session.Status
	d.OnScan = func(_ time.Time, views []session.View) {
		c := d.NotifyConfig()
		prev = notify.Watch(prev, views, n, map[session.Status]bool{session.Waiting: c.NeedsYou, session.Done: c.Done})
	}
}

func envOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

// taskPolicy turns XERM_AUTOSTART_HOURS="22-6" into a within-hours policy; empty means always ask.
func taskPolicy(s string) tasks.Policy {
	var a, b int
	if n, _ := fmt.Sscanf(s, "%d-%d", &a, &b); n == 2 && a >= 0 && a <= 23 && b >= 1 && b <= 24 {
		return tasks.Policy{Mode: "within_hours", StartHour: a, EndHour: b}
	}
	return tasks.Policy{}
}

// freeMB is MemAvailable from /proc/meminfo.
func freeMB() int {
	b, err := os.ReadFile("/proc/meminfo")
	if err != nil {
		return 0
	}
	for _, l := range strings.Split(string(b), "\n") {
		var kb int
		if n, _ := fmt.Sscanf(l, "MemAvailable: %d kB", &kb); n == 1 {
			return kb / 1024
		}
	}
	return 0
}

// backfillHours seeds the hours history from the last 14 days of transcripts, once per data directory.
func backfillHours(d *daemon.Daemon) {
	marker := filepath.Join(dataDir(), "hours.backfilled")
	if _, err := os.Stat(marker); err == nil {
		return
	}
	d.HoursStore.Merge(d.Store.Backfill(time.Now(), 14))
	_ = os.WriteFile(marker, []byte(time.Now().Format(time.RFC3339)+"\n"), 0o600)
}

// releaseMemory hands freed heap back to the system once a minute. The daemon spends most of its life idle
// after short bursts (graph build, search index, transcript scans); without this the resident size stays at
// the burst peak.
func releaseMemory(ctx context.Context) {
	debug.SetGCPercent(100) // the default; a lower value or a memory limit made the collector spin and cost more CPU than it saved
	t := time.NewTicker(time.Minute)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			debug.FreeOSMemory()
		}
	}
}
