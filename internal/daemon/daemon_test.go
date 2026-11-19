package daemon

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/session"
	"xerm/internal/store"
	"xerm/internal/usage"
)

func TestTickBumpsVersionOnlyOnChange(t *testing.T) {
	drop := t.TempDir()
	d := &Daemon{Store: store.New(t.TempDir(), drop), Hours: 12}
	now := time.Unix(2_000_000, 0)
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","cwd":"/p","status":"working","updated":1999990}`), 0o644)

	d.Tick(now, false)
	_, v1 := d.Snapshot()
	d.Tick(now, false) // identical content, later timestamp must not count as a change
	_, v2 := d.Snapshot()
	if v1 != v2 {
		t.Fatalf("version changed without a change: %d -> %d", v1, v2)
	}

	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","cwd":"/p","status":"done","updated":1999995}`), 0o644)
	d.Tick(now, false)
	rep, v3 := d.Snapshot()
	if v3 == v2 || rep.Counts.Done != 1 {
		t.Fatalf("change not detected: v %d -> %d counts %+v", v2, v3, rep.Counts)
	}
}

func TestOnScanReceivesViews(t *testing.T) {
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","cwd":"/p","status":"waiting","updated":1999990}`), 0o644)
	var got []session.View
	d := &Daemon{Store: store.New(t.TempDir(), drop), Hours: 12, OnScan: func(_ time.Time, v []session.View) { got = v }}
	d.Tick(time.Unix(2_000_000, 0), false)
	if len(got) != 1 || got[0].Status != session.Waiting {
		t.Fatalf("onScan views = %+v", got)
	}
}

func TestTickFillsUsageFromLiveFiles(t *testing.T) {
	live := t.TempDir()
	now := time.Unix(2_000_000, 0)
	os.WriteFile(filepath.Join(live, "s.json"), []byte(`{"session_id":"s","five_hour_pct":85,"five_hour_resets":2003600,"seven_day_pct":30,"updated_at":1999990}`), 0o644)
	d := &Daemon{Store: store.New(t.TempDir(), t.TempDir()), Hours: 12, LiveDir: live}
	d.Tick(now, false)
	rep, _ := d.Snapshot()
	if rep.Usage == nil || !rep.Usage.Known || rep.Usage.FiveHourPct != 85 || rep.Usage.FiveHourResetsIn != 3600 {
		t.Fatalf("usage = %+v", rep.Usage)
	}
	if len(rep.Usage.Warnings) == 0 || rep.Usage.Warnings[0].Kind != "prepare-handoff" {
		t.Fatalf("warnings = %+v", rep.Usage.Warnings)
	}
}

func TestUsageSamplesTrimmedToSixHours(t *testing.T) {
	live := t.TempDir()
	os.WriteFile(filepath.Join(live, "s.json"), []byte(`{"session_id":"s","five_hour_pct":10,"updated_at":1}`), 0o644)
	d := &Daemon{Store: store.New(t.TempDir(), t.TempDir()), LiveDir: live}
	base := time.Unix(2_000_000, 0)
	for i := 0; i < 10; i++ {
		d.Tick(base.Add(time.Duration(i)*time.Hour), false)
	}
	if n := d.SampleCount(); n > 7 {
		t.Fatalf("kept %d samples, want at most 7 (6 h at 1 h spacing)", n)
	}
}

type recNotifier struct{ n int }

func (r *recNotifier) Send(title, body, key string) { r.n++ }

func TestDaemonPreparesHandoffOnWarning(t *testing.T) {
	live, drop, ho := t.TempDir(), t.TempDir(), t.TempDir()
	now := time.Unix(2_000_000, 0)
	os.WriteFile(filepath.Join(live, "s.json"), []byte(`{"session_id":"s","five_hour_pct":85,"five_hour_resets":2003600,"updated_at":1999990}`), 0o644)
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"agent1","cwd":"/p","status":"working","updated":1999995,"resume":"x --resume agent1"}`), 0o644)
	rn := &recNotifier{}
	d := &Daemon{Store: store.New(t.TempDir(), drop), LiveDir: live, HandoffDir: ho, Notifier: rn}

	d.Tick(now, false)
	b, err := os.ReadFile(filepath.Join(ho, "agent1.md"))
	if err != nil || !strings.Contains(string(b), "x --resume agent1") {
		t.Fatalf("handoff not stored: %v %q", err, b)
	}
	if rn.n != 1 {
		t.Fatalf("notifications = %d, want 1", rn.n)
	}
	d.Tick(now.Add(10*time.Second), false)
	if rn.n != 1 {
		t.Fatalf("notified again in the same window: %d", rn.n)
	}
}

func TestNoHandoffBelowThreshold(t *testing.T) {
	live, drop, ho := t.TempDir(), t.TempDir(), t.TempDir()
	os.WriteFile(filepath.Join(live, "s.json"), []byte(`{"session_id":"s","five_hour_pct":40,"five_hour_resets":2003600,"updated_at":1999990}`), 0o644)
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"agent1","cwd":"/p","status":"working","updated":1999995}`), 0o644)
	d := &Daemon{Store: store.New(t.TempDir(), drop), LiveDir: live, HandoffDir: ho, Notifier: &recNotifier{}}
	d.Tick(time.Unix(2_000_000, 0), false)
	if m, _ := filepath.Glob(filepath.Join(ho, "*.md")); len(m) != 0 {
		t.Fatalf("unexpected handoffs: %v", m)
	}
}

func TestHandoffNeverWritesOutsideDir(t *testing.T) {
	parent := t.TempDir()
	ho := filepath.Join(parent, "handoffs")
	d := &Daemon{HandoffDir: ho, Notifier: &recNotifier{}}
	u := &usage.Summary{Known: true, FiveHourResetsAt: 1, Warnings: []usage.Warning{{Kind: "prepare-handoff"}}}
	d.prepareHandoffs(time.Unix(2_000_000, 0), []session.View{{SID: "../escape", Status: session.Working, CWD: "/p"}}, u)
	if _, err := os.Stat(filepath.Join(parent, "escape.md")); err == nil {
		t.Fatal("handoff escaped its directory")
	}
	if m, _ := filepath.Glob(filepath.Join(ho, "*.md")); len(m) != 1 {
		t.Fatalf("handoffs = %v", m)
	}
}

func TestHandoffFiresWhenResetsAtMissing(t *testing.T) {
	live, drop, ho := t.TempDir(), t.TempDir(), t.TempDir()
	os.WriteFile(filepath.Join(live, "s.json"), []byte(`{"session_id":"s","five_hour_pct":85,"updated_at":1999990}`), 0o644)
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"agent1","cwd":"/p","status":"working","updated":1999995}`), 0o644)
	rn := &recNotifier{}
	d := &Daemon{Store: store.New(t.TempDir(), drop), LiveDir: live, HandoffDir: ho, Notifier: rn}
	d.Tick(time.Unix(2_000_000, 0), false)
	if rn.n != 1 {
		t.Fatalf("notifications = %d, want 1 even without resets_at", rn.n)
	}
}
