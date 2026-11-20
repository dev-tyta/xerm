package wakabeat

import (
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"xerm/internal/session"
)

func TestOneHeartbeatPerWorkingProjectPerInterval(t *testing.T) {
	var mu sync.Mutex
	var calls [][]string
	s := &Sender{CLI: "wk", Run: func(name string, args ...string) error {
		mu.Lock()
		calls = append(calls, append([]string{name}, args...))
		mu.Unlock()
		return nil
	}}
	now := time.Unix(1_800_000_000, 0)
	views := []session.View{
		{Project: "xerm", CWD: "/p/xerm", Status: session.Working},
		{Project: "xerm", CWD: "/p/xerm", Status: session.Working}, // a second agent in the same project: still one heartbeat
		{Project: "idle", CWD: "/p/idle", Status: session.Idle},
		{Project: "done", CWD: "/p/done", Status: session.Done},
		{Project: "", CWD: "", Status: session.Working},
	}
	s.Observe(views, now)
	s.Observe(views, now.Add(30*time.Second)) // too soon
	time.Sleep(50 * time.Millisecond)
	mu.Lock()
	if len(calls) != 1 {
		t.Fatalf("calls = %v", calls)
	}
	got := strings.Join(calls[0], " ")
	mu.Unlock()
	for _, want := range []string{"wk", "--entity xerm", "--entity-type app", `--category ai coding`, "--project xerm", "--write", "--time 1800000000"} {
		if !strings.Contains(got, want) {
			t.Fatalf("missing %q in %s", want, got)
		}
	}
	s.Observe(views, now.Add(3*time.Minute))
	time.Sleep(50 * time.Millisecond)
	mu.Lock()
	defer mu.Unlock()
	if len(calls) != 2 {
		t.Fatalf("after the interval, calls = %d", len(calls))
	}
}

func TestNilSenderIsSafeAndOffSwitchWorks(t *testing.T) {
	var s *Sender
	s.Observe([]session.View{{Project: "x", CWD: "/x", Status: session.Working}}, time.Now())
	t.Setenv("XERM_WAKATIME", "off")
	if Find() != "" {
		t.Fatal("off switch ignored")
	}
}

func TestTheSettingsChoiceTurnsReportingOffAndOn(t *testing.T) {
	var calls atomic.Int32
	s := &Sender{CLI: "wk", StatePath: t.TempDir() + "/r.json", Run: func(string, ...string) error { calls.Add(1); return nil }}
	v := []session.View{{Project: "x", CWD: "/x", Status: session.Working}}
	if !s.Enabled() {
		t.Fatal("default must be on")
	}
	if err := s.SetEnabled(false); err != nil {
		t.Fatal(err)
	}
	s.Observe(v, time.Now())
	time.Sleep(30 * time.Millisecond)
	if calls.Load() != 0 || s.Enabled() {
		t.Fatalf("calls=%d enabled=%v while off", calls.Load(), s.Enabled())
	}
	_ = s.SetEnabled(true)
	s.Observe(v, time.Now())
	time.Sleep(50 * time.Millisecond)
	if calls.Load() != 1 {
		t.Fatalf("calls = %d after turning it back on", calls.Load())
	}
}
