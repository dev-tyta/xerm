package hours

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/dropin"
	"xerm/internal/session"
)

// slotOf returns the absolute 10-minute slot containing t.
func slotOf(t time.Time) int64 { return t.Unix() / 600 }

func viewWith(project string, now time.Time, active ...time.Time) session.View {
	act := make([]int, dropin.Slots)
	ns := slotOf(now)
	for _, a := range active {
		act[int(slotOf(a)-(ns-dropin.Slots+1))] = 2
	}
	return session.View{Project: project, Activity: act}
}

func utc(d, h, m int) time.Time { return time.Date(2026, 11, d, h, m, 0, 0, time.UTC) }

func TestIntervalMergeAndSplit(t *testing.T) {
	now := utc(19, 12, 0)
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	// 09:00-09:20 (2 slots), gap slot at 09:20, 09:30-09:40 (1 slot): gap of one empty slot splits.
	s.Record(now, []session.View{viewWith("p", now, utc(19, 9, 0), utc(19, 9, 10), utc(19, 9, 30))})
	iv := s.Intervals("p", utc(19, 0, 0), utc(20, 0, 0))
	if len(iv) != 2 || iv[0].End.Sub(iv[0].Start) != 20*time.Minute || iv[1].End.Sub(iv[1].Start) != 10*time.Minute {
		t.Fatalf("intervals = %+v", iv)
	}
}

func TestOutsideHoursTotal(t *testing.T) {
	now := utc(19, 20, 0) // Thursday
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	s.Record(now, []session.View{viewWith("p", now, utc(19, 10, 0), utc(19, 10, 10), utc(19, 19, 0))})
	set := Settings{StartHour: 9, EndHour: 18, Days: []int{1, 2, 3, 4, 5}}
	w := s.Week(now, time.UTC, set)
	if w.AgentMinutes != 30 || w.OutsideMinutes != 10 {
		t.Fatalf("week = %+v", w)
	}
	if w.Days[3].Projects["p"] != 30 { // Thursday = index 3 (Mon first)
		t.Fatalf("thursday = %+v", w.Days[3])
	}
}

func TestWeekendIsOutsideHours(t *testing.T) {
	now := utc(21, 12, 0) // Saturday
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	s.Record(now, []session.View{viewWith("p", now, utc(21, 10, 0))})
	w := s.Week(now, time.UTC, Settings{StartHour: 9, EndHour: 18, Days: []int{1, 2, 3, 4, 5}})
	if w.OutsideMinutes != 10 {
		t.Fatalf("week = %+v", w)
	}
}

func TestDSTBoundaryDay(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Skip("no tzdata")
	}
	now := time.Date(2026, 3, 8, 15, 0, 0, 0, loc) // spring forward: 23-hour day
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	a := time.Date(2026, 3, 8, 9, 0, 0, 0, loc)
	s.Record(now, []session.View{viewWith("p", now, a, a.Add(10*time.Minute))})
	w := s.Week(now, loc, Settings{StartHour: 9, EndHour: 18, Days: []int{0, 1, 2, 3, 4, 5, 6}})
	if w.AgentMinutes != 20 || w.OutsideMinutes != 0 {
		t.Fatalf("week = %+v", w)
	}
	if w.Days[6].Projects["p"] != 20 { // Sunday
		t.Fatalf("sunday = %+v", w.Days[6])
	}
}

func TestRecordIsIdempotentAndPersists(t *testing.T) {
	now := utc(19, 12, 0)
	p := filepath.Join(t.TempDir(), "h.jsonl")
	s := &Store{Path: p}
	v := []session.View{viewWith("p", now, utc(19, 9, 0))}
	s.Record(now, v)
	s.Record(now, v)
	b, _ := os.ReadFile(p)
	if n := countLines(b); n != 1 {
		t.Fatalf("lines = %d, want 1", n)
	}
	s2 := &Store{Path: p}
	if w := s2.Week(now, time.UTC, Settings{StartHour: 0, EndHour: 24, Days: []int{1, 2, 3, 4, 5, 6, 0}}); w.AgentMinutes != 10 {
		t.Fatalf("reloaded week = %+v", w)
	}
}

func TestCorruptLinesAreSkipped(t *testing.T) {
	p := filepath.Join(t.TempDir(), "h.jsonl")
	os.WriteFile(p, []byte("{bad\n{\"p\":\"x\",\"s\":1,\"n\":1}\n{\"p\":\"y\",\"s\":"), 0o600)
	s := &Store{Path: p}
	if w := s.Week(utc(19, 12, 0), time.UTC, Settings{StartHour: 0, EndHour: 24}); w.AgentMinutes != 0 {
		t.Fatalf("week = %+v", w) // slot 1 is 1970: outside this week, but must not crash
	}
}

func TestHandsOnUsesIdleSource(t *testing.T) {
	now := utc(19, 12, 5)
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	s.RecordHands(now, func() (time.Duration, bool) { return 5 * time.Second, true })
	s.RecordHands(utc(19, 13, 5), func() (time.Duration, bool) { return 10 * time.Minute, true }) // idle: not counted
	s.RecordHands(utc(19, 14, 5), func() (time.Duration, bool) { return 0, false })               // unknown: not counted
	if w := s.Week(utc(19, 15, 0), time.UTC, Settings{StartHour: 0, EndHour: 24}); w.HandsMinutes != 10 {
		t.Fatalf("hands = %+v", w)
	}
}

func countLines(b []byte) int {
	n := 0
	for _, c := range b {
		if c == '\n' {
			n++
		}
	}
	return n
}

func TestSettingsValidateAndRoundTrip(t *testing.T) {
	p := filepath.Join(t.TempDir(), "hours.json")
	if got := LoadSettings(p); got.StartHour != 9 || got.EndHour != 18 {
		t.Fatalf("defaults = %+v", got)
	}
	if err := SaveSettings(p, Settings{StartHour: 18, EndHour: 9}); err == nil {
		t.Fatal("accepted start >= end")
	}
	if err := SaveSettings(p, Settings{StartHour: 7, EndHour: 15, Days: []int{1, 2}, TZ: "Africa/Lagos"}); err != nil {
		t.Fatal(err)
	}
	if got := LoadSettings(p); got.StartHour != 7 || got.TZ != "Africa/Lagos" {
		t.Fatalf("loaded = %+v", got)
	}
	os.WriteFile(p, []byte("{broken"), 0o600)
	if got := LoadSettings(p); got.StartHour != 9 {
		t.Fatal("corrupt file must fall back to defaults")
	}
}

func TestMergeBackfillAppearsInWeekAndPersists(t *testing.T) {
	now := utc(19, 12, 0)
	p := filepath.Join(t.TempDir(), "h.jsonl")
	s := &Store{Path: p}
	s.Merge(map[string]map[int64]int{"p": {slotOf(utc(18, 10, 0)): 5, slotOf(utc(18, 10, 10)): 1}})
	s.Merge(map[string]map[int64]int{"p": {slotOf(utc(18, 10, 0)): 5}}) // same data again: no duplicates
	set := Settings{StartHour: 0, EndHour: 24}
	if w := (&Store{Path: p}).Week(now, time.UTC, set); w.AgentMinutes != 20 {
		t.Fatalf("week = %+v", w)
	}
	b, _ := os.ReadFile(p)
	if countLines(b) != 2 {
		t.Fatalf("lines = %d", countLines(b))
	}
}

func TestTodayClockMinutesAreWallClockOnDSTDay(t *testing.T) { // review minor
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Skip("no tzdata")
	}
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	day := time.Date(2026, 3, 8, 0, 0, 0, 0, loc) // spring forward at 02:00
	a := time.Date(2026, 3, 8, 9, 0, 0, 0, loc)
	now := time.Date(2026, 3, 8, 15, 0, 0, 0, loc)
	s.Record(now, []session.View{viewWith("p", now, a)})
	got := s.ProjectClockIntervals("p", day, day.AddDate(0, 0, 1))
	if len(got) != 1 || got[0][0] != 9*60 || got[0][1] != 9*60+10 {
		t.Fatalf("got = %v, want 09:00-09:10 wall clock", got)
	}
}

func TestCompactDropsDuplicatesAndOldSlotsKeepsTotals(t *testing.T) {
	now := utc(19, 12, 0)
	p := filepath.Join(t.TempDir(), "h.jsonl")
	s := &Store{Path: p}
	for n := 1; n <= 6; n++ { // the count rises 6 times in the same slot: 6 lines today
		a := make([]int, dropin.Slots)
		a[int(slotOf(utc(19, 9, 0))-(slotOf(now)-dropin.Slots+1))] = n
		s.Record(now, []session.View{{Project: "p", Activity: a}})
	}
	s.Merge(map[string]map[int64]int{"p": {slotOf(now.AddDate(0, 0, -90)): 3}}) // a 90-day-old slot
	before, _ := os.ReadFile(p)
	if err := s.Compact(now, 60); err != nil {
		t.Fatal(err)
	}
	after, _ := os.ReadFile(p)
	if countLines(after) != 1 || countLines(before) < 7 {
		t.Fatalf("lines before=%d after=%d", countLines(before), countLines(after))
	}
	if w := s.Week(now, time.UTC, Settings{StartHour: 0, EndHour: 24}); w.AgentMinutes != 10 {
		t.Fatalf("week changed by compaction: %+v", w)
	}
	if w := (&Store{Path: p}).Week(now, time.UTC, Settings{StartHour: 0, EndHour: 24}); w.AgentMinutes != 10 {
		t.Fatalf("reloaded week = %+v", w)
	}
	s.Record(now, []session.View{viewWith("p", now, utc(19, 11, 0))}) // still appendable afterwards
	if b, _ := os.ReadFile(p); countLines(b) != 2 {
		t.Fatalf("append after compact lost a line: %d", countLines(b))
	}
}

func TestWorkingAgentKeepsTheCurrentSlotActive(t *testing.T) {
	now := utc(19, 12, 5)
	s := &Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	s.RecordWorking(now, []string{"p", "", "q"})
	s.RecordWorking(now, []string{"p"}) // same slot again: no duplicate line
	iv := s.Intervals("p", utc(19, 0, 0), utc(20, 0, 0))
	if len(iv) != 1 || iv[0].Start != time.Unix(slotOf(now)*600, 0) {
		t.Fatalf("intervals = %+v", iv)
	}
	if b, _ := os.ReadFile(s.Path); countLines(b) != 2 {
		t.Fatalf("lines = %d, want 2 (p and q once each)", countLines(b))
	}
}

func TestCompactRefusesToRewriteALogItCouldNotRead(t *testing.T) { // review minor
	dir := t.TempDir()
	p := filepath.Join(dir, "h.jsonl")
	os.WriteFile(p, []byte(`{"p":"x","s":1000000,"n":3}`+"\n"), 0o600)
	os.Chmod(p, 0)
	defer os.Chmod(p, 0o600)
	if os.Geteuid() == 0 {
		t.Skip("root reads everything")
	}
	s := &Store{Path: p}
	if err := s.Compact(time.Now(), 60); err == nil {
		t.Fatal("compacted an unreadable log")
	}
	os.Chmod(p, 0o600)
	if b, _ := os.ReadFile(p); !strings.Contains(string(b), `"n":3`) {
		t.Fatalf("history was lost: %q", b)
	}
}

func TestCompactStillWorksOnAMissingLog(t *testing.T) {
	s := &Store{Path: filepath.Join(t.TempDir(), "none.jsonl")}
	if err := s.Compact(time.Now(), 60); err != nil {
		t.Fatal(err)
	}
}
