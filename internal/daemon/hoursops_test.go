package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/dropin"
	"xerm/internal/hours"
	"xerm/internal/store"
)

func hoursDaemon(t *testing.T) *Daemon {
	t.Helper()
	dir := t.TempDir()
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"a","cwd":"/p/demo","status":"working","updated":1999995}`), 0o644)
	return &Daemon{Store: store.New(t.TempDir(), drop), Hours: 12,
		HoursStore: &hours.Store{Path: filepath.Join(dir, "h.jsonl")}, HoursPath: filepath.Join(dir, "hours.json"),
		Idle: func() (time.Duration, bool) { return time.Second, true }}
}

func TestHoursSettingsRoundTripAndValidation(t *testing.T) {
	d := hoursDaemon(t)
	if _, err := d.Handle("hours.settings", json.RawMessage(`{"start_hour":18,"end_hour":9}`)); err == nil {
		t.Fatal("accepted impossible hours")
	}
	if _, err := d.Handle("hours.settings", json.RawMessage(`{"start_hour":8,"end_hour":16,"days":[1,2,3]}`)); err != nil {
		t.Fatal(err)
	}
	res, _ := d.Handle("hours.settings", nil)
	if s := res.(hours.Settings); s.StartHour != 8 || len(s.Days) != 3 {
		t.Fatalf("settings = %+v", s)
	}
}

func TestHoursWeekReturnsSettingsAndWorks(t *testing.T) {
	d := hoursDaemon(t)
	d.Tick(time.Now(), false)
	res, err := d.Handle("hours.week", nil)
	if err != nil {
		t.Fatal(err)
	}
	b, _ := json.Marshal(res)
	var out struct {
		Week     hours.Week     `json:"week"`
		Settings hours.Settings `json:"settings"`
	}
	json.Unmarshal(b, &out)
	if !strings.Contains(string(b), `"today"`) || !strings.Contains(string(b), `"hands"`) {
		t.Fatalf("missing today/hands: %s", b)
	}
	if out.Settings.EndHour != 18 || out.Week.Start == "" {
		t.Fatalf("out = %s", b)
	}
	var today struct {
		Today map[string]any `json:"today"`
	}
	json.Unmarshal(b, &today)
	for p, v := range today.Today {
		if v == nil {
			t.Fatalf("project %q has null intervals; clients cannot tell that from missing data", p)
		}
	}
	_ = dropin.Slots
}

func TestHoursDisabledWhenNoStore(t *testing.T) {
	d := &Daemon{Store: store.New(t.TempDir(), t.TempDir())}
	if _, err := d.Handle("hours.week", nil); err == nil {
		t.Fatal("expected error")
	}
}
