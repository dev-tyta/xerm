package transcript

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestSlotsCountsEventsPerTenMinutesAndFindsCWD(t *testing.T) {
	p := filepath.Join(t.TempDir(), "s.jsonl")
	t0 := time.Date(2026, 11, 18, 10, 0, 0, 0, time.UTC)
	line := func(d time.Duration, extra string) string {
		return `{"timestamp":"` + t0.Add(d).Format(time.RFC3339) + `"` + extra + `}` + "\n"
	}
	body := line(0, `,"cwd":"/home/u/proj"`) + line(2*time.Minute, "") + line(11*time.Minute, "") + "{torn\n" + `{"no":"timestamp"}` + "\n" + line(-48*time.Hour, "")
	os.WriteFile(p, []byte(body), 0o600)
	cwd, slots, err := Slots(p, t0.Add(-24*time.Hour).Unix())
	if err != nil || cwd != "/home/u/proj" {
		t.Fatalf("cwd=%q err=%v", cwd, err)
	}
	s0 := t0.Unix() / 600
	if len(slots) != 2 || slots[s0] != 2 || slots[s0+1] != 1 {
		t.Fatalf("slots = %v (events before 'from' must be ignored)", slots)
	}
}
