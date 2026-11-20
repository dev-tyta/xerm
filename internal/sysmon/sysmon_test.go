package sysmon

import (
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

type fakeProc struct{ root string }

func newFake(t *testing.T, memAvailKB, memTotalKB int, psiMem, psiCPU float64) *fakeProc {
	t.Helper()
	f := &fakeProc{root: t.TempDir()}
	f.write("meminfo", fmt.Sprintf("MemTotal: %d kB\nMemAvailable: %d kB\nSwapTotal: 1000 kB\nSwapFree: 400 kB\n", memTotalKB, memAvailKB))
	f.write("stat", "cpu  100 0 100 800 0 0 0 0 0 0\n")
	f.write("pressure/memory", fmt.Sprintf("some avg10=%.2f avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n", psiMem))
	f.write("pressure/cpu", fmt.Sprintf("some avg10=%.2f avg60=0.00 avg300=0.00 total=0\n", psiCPU))
	f.write("pressure/io", "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
	return f
}

func (f *fakeProc) write(rel, body string) {
	p := filepath.Join(f.root, rel)
	_ = os.MkdirAll(filepath.Dir(p), 0o755)
	_ = os.WriteFile(p, []byte(body), 0o644)
}

// proc adds a process: ticks = utime+stime, resident/shared in pages.
func (f *fakeProc) proc(pid int, comm string, ticks, resident, shared int, cmdline ...string) {
	f.write(fmt.Sprintf("%d/stat", pid), fmt.Sprintf("%d (%s) S 1 1 1 0 -1 0 0 0 0 0 %d 0 0 0 20 0 1 0 0 0 0\n", pid, comm, ticks))
	f.write(fmt.Sprintf("%d/statm", pid), fmt.Sprintf("5000 %d %d 0 0 0 0\n", resident, shared))
	f.write(fmt.Sprintf("%d/cmdline", pid), strings.Join(cmdline, "\x00")+"\x00")
}

func sampler(f *fakeProc, clock *time.Time) *Sampler {
	return &Sampler{ProcRoot: f.root, Now: func() time.Time { return *clock }, PageSize: 4096, Hz: 100, NCPU: 4}
}

func TestGroupsChromeAsOneApp(t *testing.T) {
	f := newFake(t, 4_000_000, 8_000_000, 0, 0)
	f.proc(10, "chrome", 0, 25600, 0) // 100 MB private each
	f.proc(11, "chrome", 0, 25600, 0)
	f.proc(12, "chrome", 0, 25600, 0)
	now := time.Unix(1000, 0)
	snap := sampler(f, &now).Sample()
	if len(snap.TopMem) == 0 || snap.TopMem[0].Name != "Chrome" || snap.TopMem[0].Procs != 3 || snap.TopMem[0].MB != 300 {
		t.Fatalf("top mem = %+v", snap.TopMem)
	}
}

func TestPrivateMemoryExcludesShared(t *testing.T) {
	f := newFake(t, 4_000_000, 8_000_000, 0, 0)
	f.proc(10, "sublime_text", 0, 51200, 25600) // 200 MB resident, 100 MB shared -> 100 MB private
	now := time.Unix(1000, 0)
	snap := sampler(f, &now).Sample()
	if snap.TopMem[0].Name != "Sublime Text" || snap.TopMem[0].MB != 100 {
		t.Fatalf("top mem = %+v", snap.TopMem)
	}
}

func TestSlowMemoryWhenPSIHigh(t *testing.T) {
	f := newFake(t, 4_000_000, 8_000_000, 12, 0)
	f.proc(10, "chrome", 0, 256000, 0)
	f.proc(11, "node", 0, 1000, 0, "node", "vite.js")
	now := time.Unix(1000, 0)
	snap := sampler(f, &now).Sample()
	if snap.Slow == nil || snap.Slow.Kind != "memory" || snap.Slow.Who != "Chrome" {
		t.Fatalf("slow = %+v", snap.Slow)
	}
}

func TestSlowMemoryWhenAvailableLow(t *testing.T) {
	f := newFake(t, 500_000, 8_000_000, 0, 0) // 6% available
	f.proc(10, "chrome", 0, 1000, 0)
	now := time.Unix(1000, 0)
	if snap := sampler(f, &now).Sample(); snap.Slow == nil || snap.Slow.Kind != "memory" {
		t.Fatalf("slow = %+v", snap.Slow)
	}
}

func TestSlowCPUNeedsThirtyPercentCulprit(t *testing.T) {
	f := newFake(t, 4_000_000, 8_000_000, 0, 50)
	f.proc(10, "claude", 0, 1000, 0)
	now := time.Unix(1000, 0)
	s := sampler(f, &now)
	s.Sample() // prime CPU counters
	now = now.Add(time.Second)
	f.proc(10, "claude", 150, 1000, 0) // +150 ticks in 1 s = 150% of one core
	snap := s.Sample()
	if snap.Slow == nil || snap.Slow.Kind != "cpu" || snap.Slow.Who != "Claude Code" {
		t.Fatalf("slow = %+v", snap.Slow)
	}

	now = now.Add(time.Second)
	f.proc(10, "claude", 160, 1000, 0) // only +10 ticks: busy system but no single culprit
	if snap := s.Sample(); snap.Slow != nil {
		t.Fatalf("slow = %+v, want none", snap.Slow)
	}
}

func TestInlinePythonNamedByInterpreter(t *testing.T) {
	f := newFake(t, 4_000_000, 8_000_000, 0, 0)
	f.proc(10, "python3", 0, 50000, 0, "python3", "-c", "while True: pass")
	f.proc(11, "bash", 0, 40000, 0, "bash", "/x/post-tool-hook.sh")
	now := time.Unix(1000, 0)
	snap := sampler(f, &now).Sample()
	names := map[string]bool{}
	for _, g := range snap.TopMem {
		names[g.Name] = true
	}
	if !names["python3 -c"] || !names["post-tool-hook.sh"] {
		t.Fatalf("names = %v", names)
	}
}

func TestMemorySummary(t *testing.T) {
	f := newFake(t, 2_000_000, 8_000_000, 0, 0)
	now := time.Unix(1000, 0)
	snap := sampler(f, &now).Sample()
	if snap.Mem.TotalMB != 7812 || snap.Mem.AvailMB != 1953 || snap.Mem.Pct != 75 || snap.Mem.SwapUsedMB != 0 {
		t.Fatalf("mem = %+v", snap.Mem)
	}
}

func TestNetRatesSkipLoopbackAndContainersAndAreBytesPerSecond(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "net"), 0o755); err != nil {
		t.Fatal(err)
	}
	write := func(rx, tx int) {
		body := "Inter-|   Receive\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n" +
			"    lo: 999999 1 0 0 0 0 0 0 999999 1 0 0 0 0 0 0\n" +
			" docker0: 777777 1 0 0 0 0 0 0 777777 1 0 0 0 0 0 0\n" +
			" wlp2s0: " + strconv.Itoa(rx) + " 1 0 0 0 0 0 0 " + strconv.Itoa(tx) + " 1 0 0 0 0 0 0\n"
		if err := os.WriteFile(filepath.Join(root, "net", "dev"), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	now := time.Unix(1000, 0)
	s := &Sampler{ProcRoot: root, Now: func() time.Time { return now }}
	write(1000, 500)
	if n := s.netRates(now); n.RxBps != 0 || n.TxBps != 0 {
		t.Fatalf("first sample has no rate: %+v", n)
	}
	write(3000, 900)
	now = now.Add(2 * time.Second)
	if n := s.netRates(now); n.RxBps != 1000 || n.TxBps != 200 {
		t.Fatalf("rates = %+v", n)
	}
	write(10, 10) // counters reset (interface restarted): no negative rate
	now = now.Add(time.Second)
	if n := s.netRates(now); n.RxBps != 0 || n.TxBps != 0 {
		t.Fatalf("reset = %+v", n)
	}
}
