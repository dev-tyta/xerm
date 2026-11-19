package report

import (
	"testing"
	"time"

	"xerm/internal/hours"
	"xerm/internal/session"
)

var loc = time.FixedZone("WAT", 3600)

func ts(day, hm string) int64 {
	t, _ := time.ParseInLocation("2006-01-02 15:04", day+" "+hm, loc)
	return t.Unix()
}

func fixture() Input {
	w := hours.Week{Start: "2026-11-16", Projects: map[string]int{"xerm": 360, "certin": 60}, AgentMinutes: 420, OutsideMinutes: 70, HandsMinutes: 120}
	for i := range w.Days {
		w.Days[i] = hours.Day{Date: time.Date(2026, 11, 16+i, 0, 0, 0, 0, loc).Format("2006-01-02"), Projects: map[string]int{}}
	}
	w.Days[3] = hours.Day{Date: "2026-11-19", Projects: map[string]int{"xerm": 200, "certin": 60}, Total: 260}
	w.Days[2] = hours.Day{Date: "2026-11-18", Projects: map[string]int{"xerm": 160}, Total: 160}
	return Input{Loc: loc, Week: w, Views: []session.View{
		{SID: "a", Agent: "claude", Project: "xerm", Title: "Build the toolbox", Text: "Added the Toolbox screen.\nTests pass.", Status: session.Done, ToolCalls: 41, FirstTS: ts("2026-11-19", "09:00"), LastTS: ts("2026-11-19", "11:30"), Files: []string{"a.go", "b.go", "c.go", "d.go", "e.go", "f.go", "g.go"}, CostUSD: 1.25},
		{SID: "b", Agent: "claude", Project: "certin", Prompt: "Fix login", Status: session.Working, ToolCalls: 3, FirstTS: ts("2026-11-19", "10:00"), LastTS: ts("2026-11-19", "10:05")},
		{SID: "c", Agent: "claude", Project: "xerm", Title: "Older work", Status: session.Done, ToolCalls: 9, FirstTS: ts("2026-11-18", "09:00"), LastTS: ts("2026-11-18", "12:00")},
	}}
}

const wantDaily = `# Daily report: Thursday 19 November 2026

Agent time 4h 20m across 2 projects.

## Hours

| Project | Agent time |
|---|---:|
| xerm | 3h 20m |
| certin | 1h 00m |

## What each agent did

### certin

- **claude**: Fix login. Working now, 3 tool calls.

### xerm

- **claude**: Build the toolbox. Done, 41 tool calls, 7 files changed, $1.25.
  Files: a.go, b.go, c.go, d.go, e.go (+2 more)
  Last message: Added the Toolbox screen. Tests pass.
`

func TestDailyReportGolden(t *testing.T) {
	got := Daily(time.Date(2026, 11, 19, 12, 0, 0, 0, loc), fixture())
	if got != wantDaily {
		t.Fatalf("got:\n%s\nwant:\n%s", got, wantDaily)
	}
}

const wantWeekly = `# Weekly report: week of 16 November 2026

Agent time 7h 00m (1h 10m outside your hours). Hands-on 2h 00m.

## Hours by day

| Day | Agent time |
|---|---:|
| Mon 16 Nov | 0h 00m |
| Tue 17 Nov | 0h 00m |
| Wed 18 Nov | 2h 40m |
| Thu 19 Nov | 4h 20m |
| Fri 20 Nov | 0h 00m |
| Sat 21 Nov | 0h 00m |
| Sun 22 Nov | 0h 00m |

## Hours by project

| Project | Agent time | Sessions |
|---|---:|---:|
| xerm | 6h 00m | 2 |
| certin | 1h 00m | 1 |
`

func TestWeeklyReportGolden(t *testing.T) {
	got := Weekly(fixture())
	if got != wantWeekly {
		t.Fatalf("got:\n%s\nwant:\n%s", got, wantWeekly)
	}
}

func TestDailyReportWithNothingSaysSo(t *testing.T) {
	got := Daily(time.Date(2026, 11, 21, 12, 0, 0, 0, loc), fixture())
	want := "# Daily report: Saturday 21 November 2026\n\nNo agent activity recorded this day.\n"
	if got != want {
		t.Fatalf("got %q", got)
	}
}

func TestOlderDaysSayThatPerAgentDetailIsLimited(t *testing.T) {
	in := fixture()
	in.Now = time.Date(2026, 11, 19, 12, 0, 0, 0, loc)
	got := Daily(time.Date(2026, 11, 18, 12, 0, 0, 0, loc), in)
	if !contains(got, "only kept for the last 12 hours") {
		t.Fatalf("no note for yesterday:\n%s", got)
	}
	if got := Daily(time.Date(2026, 11, 19, 12, 0, 0, 0, loc), in); contains(got, "only kept") {
		t.Fatalf("note on today's report:\n%s", got)
	}
	if got := Daily(time.Date(2026, 11, 14, 12, 0, 0, 0, loc), in); !contains(got, "No agent activity") || !contains(got, "only kept") {
		t.Fatalf("empty old day:\n%s", got)
	}
}

func contains(s, sub string) bool {
	return len(sub) == 0 || (len(s) >= len(sub) && indexOf(s, sub) >= 0)
}

func indexOf(s, sub string) int {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return i
		}
	}
	return -1
}
