package usage

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestReadLiveParsesFilesAndSkipsGarbage(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "s1.json"), []byte(`{"session_id":"s1","five_hour_pct":42.5,"five_hour_resets":1800000000,"seven_day_pct":10,"context_pct":33,"cost_usd":1.25,"updated_at":1700000000}`), 0o644)
	os.WriteFile(filepath.Join(dir, "junk.json"), []byte(`{nope`), 0o644)
	got := ReadLive(dir)
	if len(got) != 1 || got[0].SessionID != "s1" || got[0].FiveHourPct != 42.5 || got[0].FiveHourResets != 1800000000 || got[0].ContextPct != 33 {
		t.Fatalf("got %+v", got)
	}
}

func TestBurnRateFromSamples(t *testing.T) {
	s := []Sample{{T: 0, Pct: 60}, {T: 3600, Pct: 78}}
	if r := BurnRate(s); r < 17.99 || r > 18.01 {
		t.Fatalf("rate = %v, want 18", r)
	}
}

func TestBurnRateIgnoresSamplesBeforeWindowReset(t *testing.T) {
	// usage dropped from 95 to 3: a new window started, only samples after the drop count
	s := []Sample{{T: 0, Pct: 90}, {T: 1800, Pct: 95}, {T: 3600, Pct: 3}, {T: 7200, Pct: 13}}
	if r := BurnRate(s); r < 9.99 || r > 10.01 {
		t.Fatalf("rate = %v, want 10", r)
	}
}

func TestBurnRateUnknownWithOneSample(t *testing.T) {
	if r := BurnRate([]Sample{{T: 0, Pct: 5}}); r != 0 {
		t.Fatalf("rate = %v", r)
	}
}

func TestTimeToLimit(t *testing.T) {
	if d := TimeToLimit(80, 20); d != time.Hour {
		t.Fatalf("d = %v, want 1h", d)
	}
	if d := TimeToLimit(80, 0); d >= 0 {
		t.Fatalf("unknown rate must be negative, got %v", d)
	}
}

func TestWarningsAt80And90(t *testing.T) {
	th := DefaultThresholds()
	now := time.Unix(1_000_000, 0)
	if w := Warnings(Live{FiveHourPct: 50}, 5, th, now); len(w) != 0 {
		t.Fatalf("50%%: %+v", w)
	}
	w := Warnings(Live{FiveHourPct: 81}, 1, th, now)
	if len(w) != 1 || w[0].Kind != "prepare-handoff" {
		t.Fatalf("81%%: %+v", w)
	}
	w = Warnings(Live{FiveHourPct: 91}, 1, th, now)
	kinds := map[string]bool{}
	for _, x := range w {
		kinds[x.Kind] = true
	}
	if !kinds["prepare-handoff"] || !kinds["offer-pause"] {
		t.Fatalf("91%%: %+v", w)
	}
}

func TestWarningWhenLimitUnderThirtyMinutes(t *testing.T) {
	th := DefaultThresholds()
	// 85% at 40 %/h -> 22 min to the limit
	w := Warnings(Live{FiveHourPct: 85}, 40, th, time.Unix(1_000_000, 0))
	found := false
	for _, x := range w {
		if x.Kind == "offer-pause" {
			found = true
		}
	}
	if !found {
		t.Fatalf("expected offer-pause, got %+v", w)
	}
}

func TestSummarizeUsesNewestLive(t *testing.T) {
	now := time.Unix(1_000_000, 0)
	lives := []Live{{SessionID: "old", FiveHourPct: 10, UpdatedAt: 999_000}, {SessionID: "new", FiveHourPct: 60, FiveHourResets: 1_003_600, SevenDayPct: 20, UpdatedAt: 999_990}}
	s := Summarize(lives, []Sample{{T: 996_400, Pct: 50}, {T: 1_000_000, Pct: 60}}, DefaultThresholds(), now)
	if s.FiveHourPct != 60 || s.SevenDayPct != 20 || s.FiveHourResetsIn != 3600 || s.RatePerHour < 9.99 || s.RatePerHour > 10.01 {
		t.Fatalf("summary = %+v", s)
	}
	if s.ETASeconds != 14400 { // 40% left at 10 %/h
		t.Fatalf("eta = %d", s.ETASeconds)
	}
}

func TestStaleLiveAfterResetShowsZero(t *testing.T) {
	now := time.Unix(2000, 0)
	s := Summarize([]Live{{SessionID: "s", FiveHourPct: 90, FiveHourResets: 1000, UpdatedAt: 900}}, nil, DefaultThresholds(), now)
	if s.FiveHourPct != 0 || len(s.Warnings) != 0 {
		t.Fatalf("stale window still reported: %+v", s)
	}
}
