// Package sysmon samples RAM, CPU and pressure from /proc and names the app slowing the machine down.
// It is a Go port of the Python prototype (sysmon.py).
package sysmon

import (
	"bytes"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"
)

// Mem is the memory summary in MB.
type Mem struct {
	UsedMB     int `json:"used_mb"`
	TotalMB    int `json:"total_mb"`
	AvailMB    int `json:"avail_mb"`
	Pct        int `json:"pct"`
	SwapUsedMB int `json:"swap_used_mb"`
}

// PSI holds the 10-second "some" pressure averages (percent).
type PSI struct {
	Mem float64 `json:"mem"`
	CPU float64 `json:"cpu"`
	IO  float64 `json:"io"`
}

// Group is one app (all its processes).
type Group struct {
	Name  string `json:"name"`
	MB    int    `json:"mb,omitempty"`
	Procs int    `json:"procs,omitempty"`
	CPU   int    `json:"pct,omitempty"`
}

// Slow names the app responsible when the machine is slow.
type Slow struct {
	Kind   string `json:"kind"` // memory | disk | cpu
	Who    string `json:"who"`
	Detail string `json:"detail"`
}

// Net is the live traffic of the machine's real network links, in bytes per second.
type Net struct {
	RxBps int64 `json:"rx_bps"`
	TxBps int64 `json:"tx_bps"`
}

// Snapshot is one sample.
type Snapshot struct {
	Net    Net     `json:"net"`
	TS     float64 `json:"ts"`
	Mem    Mem     `json:"mem"`
	CPUPct int     `json:"cpu_pct"`
	NCPU   int     `json:"ncpu"`
	PSI    PSI     `json:"psi"`
	Slow   *Slow   `json:"slow"`
	TopMem []Group `json:"top_mem"`
	TopCPU []Group `json:"top_cpu"`
}

var nice = []struct{ prefix, name string }{
	{"chrome", "Chrome"}, {"chromium", "Chromium"}, {"firefox", "Firefox"}, {"claude", "Claude Code"}, {"opencode", "OpenCode"},
	{"sublime_text", "Sublime Text"}, {"plugin_host", "Sublime plugins"}, {"Xorg", "Xorg"},
	{"cinnamon", "Cinnamon desktop"}, {"dockerd", "Docker"}, {"containerd", "Docker"}, {"postgres", "PostgreSQL"},
	{"code", "VS Code"}, {"telegram-deskto", "Telegram"}, {"Telegram", "Telegram"}, {"spotify", "Spotify"},
	{"earlyoom", "earlyoom"},
}

var generic = map[string]bool{"bash": true, "sh": true, "python3": true, "python": true, "node": true, "npm": true,
	"uv": true, "uvicorn": true, "vite": true, "dash": true, "tmux: server": true, "tmux": true}

// Sampler holds the state needed to compute CPU rates between samples.
type Sampler struct {
	ProcRoot string
	Now      func() time.Time
	PageSize int
	Hz       float64
	NCPU     int

	prev     map[string]uint64
	prevIO   map[string]uint64
	prevT    time.Time
	prevCPU  [2]uint64 // total, idle
	prevNet  [2]uint64 // rx, tx bytes
	prevNetT time.Time
	havePrev bool
}

// New returns a Sampler reading the real /proc.
func New() *Sampler {
	return &Sampler{ProcRoot: "/proc", Now: time.Now, PageSize: os.Getpagesize(), Hz: 100, NCPU: runtimeNumCPU()}
}

func read(path string) []byte {
	b, _ := os.ReadFile(path)
	return b
}

func kv(text []byte, key string) int64 {
	for _, line := range strings.Split(string(text), "\n") {
		if strings.HasPrefix(line, key) {
			f := strings.Fields(line)
			if len(f) > 1 {
				n, _ := strconv.ParseInt(f[1], 10, 64)
				return n
			}
		}
	}
	return 0
}

func psi(root, name string) float64 {
	for _, line := range strings.Split(string(read(filepath.Join(root, "pressure", name))), "\n") {
		if strings.HasPrefix(line, "some") {
			for _, part := range strings.Fields(line)[1:] {
				if v, ok := strings.CutPrefix(part, "avg10="); ok {
					f, _ := strconv.ParseFloat(v, 64)
					return f
				}
			}
		}
	}
	return 0
}

// netBytes adds up received and sent bytes over real interfaces (not loopback, containers or bridges).
func netBytes(root string) (rx, tx uint64) {
	for _, line := range strings.Split(string(read(filepath.Join(root, "net", "dev"))), "\n") {
		name, rest, ok := strings.Cut(line, ":")
		name = strings.TrimSpace(name)
		if !ok || name == "lo" || strings.HasPrefix(name, "veth") || strings.HasPrefix(name, "docker") || strings.HasPrefix(name, "br-") {
			continue
		}
		f := strings.Fields(rest)
		if len(f) < 9 {
			continue
		}
		r, _ := strconv.ParseUint(f[0], 10, 64)
		t, _ := strconv.ParseUint(f[8], 10, 64)
		rx, tx = rx+r, tx+t
	}
	return
}

// netRates turns two byte counters into bytes per second since the last sample.
func (s *Sampler) netRates(now time.Time) Net {
	rx, tx := netBytes(s.ProcRoot)
	var n Net
	if !s.prevNetT.IsZero() && now.After(s.prevNetT) && rx >= s.prevNet[0] && tx >= s.prevNet[1] {
		dt := now.Sub(s.prevNetT).Seconds()
		n = Net{RxBps: int64(float64(rx-s.prevNet[0]) / dt), TxBps: int64(float64(tx-s.prevNet[1]) / dt)}
	}
	s.prevNet, s.prevNetT = [2]uint64{rx, tx}, now
	return n
}

// cmdName names a generic interpreter process by what it runs, never by inline code.
func (s *Sampler) cmdName(pid string) string {
	parts := bytes.Split(bytes.TrimRight(read(filepath.Join(s.ProcRoot, pid, "cmdline")), "\x00"), []byte{0})
	if len(parts) == 0 || len(parts[0]) == 0 {
		return ""
	}
	interp := filepath.Base(string(parts[0]))
	for i := 1; i < len(parts); i++ {
		a := string(parts[i])
		switch {
		case a == "-c":
			return interp + " -c"
		case a == "-m" && i+1 < len(parts):
			return interp + " -m " + strings.Fields(string(parts[i+1]))[0]
		case strings.HasPrefix(a, "-"):
			continue
		}
		base := strings.TrimSpace(filepath.Base(a))
		if base != "" && !strings.Contains(base, "\n") {
			if len(base) > 28 {
				base = base[:28]
			}
			return base
		}
		return interp
	}
	return ""
}

func (s *Sampler) nameOf(comm, pid string) string {
	for _, n := range nice {
		if strings.HasPrefix(comm, n.prefix) {
			return n.name
		}
	}
	if generic[comm] {
		if n := s.cmdName(pid); n != "" {
			return n
		}
	}
	return comm
}

type agg struct {
	name    string
	mb      float64
	cpu, io float64
	procs   int
}

// Sample reads /proc once and returns a snapshot. The first call has no CPU rates.
func (s *Sampler) Sample() Snapshot {
	now := s.Now()
	mi := read(filepath.Join(s.ProcRoot, "meminfo"))
	total, avail := kv(mi, "MemTotal:"), kv(mi, "MemAvailable:")
	swapUsed := kv(mi, "SwapTotal:") - kv(mi, "SwapFree:")
	p := PSI{Mem: psi(s.ProcRoot, "memory"), CPU: psi(s.ProcRoot, "cpu"), IO: psi(s.ProcRoot, "io")}
	wantIO := p.IO >= 15

	cpuPct := 0.0
	if f := strings.Fields(strings.SplitN(string(read(filepath.Join(s.ProcRoot, "stat"))), "\n", 2)[0]); len(f) > 5 {
		var tot uint64
		for i := 1; i <= 8 && i < len(f); i++ {
			n, _ := strconv.ParseUint(f[i], 10, 64)
			tot += n
		}
		u3, _ := strconv.ParseUint(f[4], 10, 64)
		u4, _ := strconv.ParseUint(f[5], 10, 64)
		idle := u3 + u4
		if s.havePrev && tot > s.prevCPU[0] {
			cpuPct = 100 * (1 - float64(idle-s.prevCPU[1])/float64(tot-s.prevCPU[0]))
		}
		s.prevCPU = [2]uint64{tot, idle}
	}

	span := 0.0
	if s.havePrev {
		span = now.Sub(s.prevT).Seconds()
	}
	groups := map[string]*agg{}
	cur, curIO := map[string]uint64{}, map[string]uint64{}
	entries, _ := os.ReadDir(s.ProcRoot)
	for _, e := range entries {
		pid := e.Name()
		if _, err := strconv.Atoi(pid); err != nil {
			continue
		}
		raw := read(filepath.Join(s.ProcRoot, pid, "stat"))
		lp, rp := bytes.IndexByte(raw, '('), bytes.LastIndexByte(raw, ')')
		if lp < 0 || rp < lp {
			continue
		}
		comm := string(raw[lp+1 : rp])
		f := strings.Fields(string(raw[rp+1:]))
		if len(f) < 13 {
			continue
		}
		ut, _ := strconv.ParseUint(f[11], 10, 64)
		st, _ := strconv.ParseUint(f[12], 10, 64)
		ticks := ut + st
		cur[pid] = ticks
		sm := strings.Fields(string(read(filepath.Join(s.ProcRoot, pid, "statm"))))
		if len(sm) < 3 {
			continue
		}
		res, _ := strconv.ParseInt(sm[1], 10, 64)
		shr, _ := strconv.ParseInt(sm[2], 10, 64)
		private := res - shr
		if private < 0 {
			private = 0
		}
		name := s.nameOf(comm, pid)
		g := groups[name]
		if g == nil {
			g = &agg{name: name}
			groups[name] = g
		}
		g.mb += float64(private) * float64(s.PageSize) / 1048576
		g.procs++
		if prev, ok := s.prev[pid]; ok && span > 0 && ticks >= prev {
			g.cpu += 100 * float64(ticks-prev) / s.Hz / span
		}
		if wantIO {
			io := read(filepath.Join(s.ProcRoot, pid, "io"))
			b := uint64(kv(io, "read_bytes:") + kv(io, "write_bytes:"))
			curIO[pid] = b
			if prev, ok := s.prevIO[pid]; ok && span > 0 && b >= prev {
				g.io += float64(b-prev) / 1048576 / span
			}
		}
	}
	s.prev, s.prevIO, s.prevT, s.havePrev = cur, curIO, now, true

	list := make([]*agg, 0, len(groups))
	for _, g := range groups {
		list = append(list, g)
	}
	byMem := append([]*agg{}, list...)
	sort.Slice(byMem, func(i, j int) bool { return byMem[i].mb > byMem[j].mb })
	byCPU := append([]*agg{}, list...)
	sort.Slice(byCPU, func(i, j int) bool { return byCPU[i].cpu > byCPU[j].cpu })
	byIO := append([]*agg{}, list...)
	sort.Slice(byIO, func(i, j int) bool { return byIO[i].io > byIO[j].io })

	availPct := 100.0
	if total > 0 {
		availPct = 100 * float64(avail) / float64(total)
	}
	var slow *Slow
	switch {
	case (p.Mem >= 5 || availPct < 12) && len(byMem) > 0:
		w := byMem[0]
		slow = &Slow{Kind: "memory", Who: w.name,
			Detail: w.name + " holds " + strconv.Itoa(int(w.mb)) + " MB; only " + strconv.Itoa(int(avail/1024)) + " MB free"}
	case wantIO && p.IO >= 20 && len(byIO) > 0 && byIO[0].io >= 1:
		w := byIO[0]
		slow = &Slow{Kind: "disk", Who: w.name, Detail: w.name + " is hammering the disk (" + strconv.Itoa(int(w.io)) + " MB/s)"}
	case (p.CPU >= 40 || cpuPct > 85) && len(byCPU) > 0 && byCPU[0].cpu >= 30:
		w := byCPU[0]
		slow = &Slow{Kind: "cpu", Who: w.name, Detail: w.name + " is using " + strconv.Itoa(int(w.cpu)) + "% of a core"}
	}

	snap := Snapshot{
		TS: float64(now.UnixNano()) / 1e9,
		Mem: Mem{UsedMB: int((total - avail) / 1024), TotalMB: int(total / 1024), AvailMB: int(avail / 1024),
			Pct: int(math.Round(100 - availPct)), SwapUsedMB: int(swapUsed / 1024)},
		CPUPct: int(math.Round(cpuPct)), NCPU: s.NCPU, PSI: p, Slow: slow, Net: s.netRates(now),
	}
	for i := 0; i < len(byMem) && i < 6; i++ {
		snap.TopMem = append(snap.TopMem, Group{Name: byMem[i].name, MB: int(byMem[i].mb), Procs: byMem[i].procs})
	}
	for i := 0; i < len(byCPU) && i < 4; i++ {
		if byCPU[i].cpu >= 1 {
			snap.TopCPU = append(snap.TopCPU, Group{Name: byCPU[i].name, CPU: int(byCPU[i].cpu)})
		}
	}
	return snap
}

func runtimeNumCPU() int { return runtime.NumCPU() }
