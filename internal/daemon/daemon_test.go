package daemon

import (
	"os"
	"path/filepath"
	"testing"
	"time"

	"xerm/internal/session"
	"xerm/internal/store"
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
