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
