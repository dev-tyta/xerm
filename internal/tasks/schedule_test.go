package tasks

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestParseSchedule(t *testing.T) {
	for _, ok := range []string{"every 1d at 02:00", "every 2h", "every 1w at 09:30", "every 30m"} {
		if _, err := ParseSchedule(ok); err != nil {
			t.Errorf("%q: %v", ok, err)
		}
	}
	for _, bad := range []string{"", "daily", "every 0d at 02:00", "every 1d", "every 1d at 25:00", "every 1h at 02:00", "every -1d at 02:00", "every 1d at 02:61"} {
		if _, err := ParseSchedule(bad); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestNextDaily(t *testing.T) {
	s, _ := ParseSchedule("every 1d at 02:00")
	from := time.Date(2026, 11, 19, 1, 0, 0, 0, time.UTC)
	if n := s.Next(from, time.UTC); !n.Equal(time.Date(2026, 11, 19, 2, 0, 0, 0, time.UTC)) {
		t.Fatalf("n = %v", n)
	}
	from = time.Date(2026, 11, 19, 2, 0, 0, 0, time.UTC) // exactly due: next is tomorrow
	if n := s.Next(from, time.UTC); !n.Equal(time.Date(2026, 11, 20, 2, 0, 0, 0, time.UTC)) {
		t.Fatalf("n = %v", n)
	}
}

func TestNextEveryTwoDaysAndWeekly(t *testing.T) {
	s, _ := ParseSchedule("every 2d at 06:00")
	from := time.Date(2026, 11, 19, 7, 0, 0, 0, time.UTC)
	if n := s.Next(from, time.UTC); !n.After(from) || n.Hour() != 6 {
		t.Fatalf("n = %v", n)
	}
	w, _ := ParseSchedule("every 1w at 09:30")
	if n := w.Next(from, time.UTC); n.Sub(from) > 7*24*time.Hour || !n.After(from) {
		t.Fatalf("n = %v", n)
	}
}

func TestNextHourly(t *testing.T) {
	s, _ := ParseSchedule("every 2h")
	from := time.Date(2026, 11, 19, 1, 0, 0, 0, time.UTC)
	if n := s.Next(from, time.UTC); !n.Equal(from.Add(2 * time.Hour)) {
		t.Fatalf("n = %v", n)
	}
}

func TestDSTDayKeepsWallClockTime(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Skip("no tzdata")
	}
	s, _ := ParseSchedule("every 1d at 09:00")
	from := time.Date(2026, 3, 7, 10, 0, 0, 0, loc) // day before US spring-forward
	n := s.Next(from, loc)
	if n.Hour() != 9 || n.Day() != 8 {
		t.Fatalf("n = %v", n)
	}
	if n.Sub(from) != 22*time.Hour+0 { // 23h day boundary: 10:00 EST -> 09:00 EDT next day = 22h
		t.Fatalf("elapsed %v", n.Sub(from))
	}
	// nonexistent local time (02:30 on spring-forward day) still yields a strictly later instant
	s2, _ := ParseSchedule("every 1d at 02:30")
	n2 := s2.Next(time.Date(2026, 3, 7, 3, 0, 0, 0, loc), loc)
	if !n2.After(time.Date(2026, 3, 7, 3, 0, 0, 0, loc)) {
		t.Fatalf("n2 = %v", n2)
	}
}

func TestLoadTemplatesSkipsCorrupt(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "a.json"), []byte(`{"title":"Nightly tests","prompt":"run tests","project":"/p","schedule":"every 1d at 02:00"}`), 0o600)
	os.WriteFile(filepath.Join(dir, "bad.json"), []byte(`{oops`), 0o600)
	os.WriteFile(filepath.Join(dir, "invalid.json"), []byte(`{"title":"","prompt":"x"}`), 0o600)
	got := LoadTemplates(dir)
	if len(got) != 1 || got[0].Title != "Nightly tests" {
		t.Fatalf("got = %+v", got)
	}
}
