// Package report writes the daily and weekly "what did my agents do" text as Markdown.
package report

import (
	"fmt"
	"sort"
	"strings"
	"time"

	"xerm/internal/hours"
	"xerm/internal/session"
)

// Input is everything a report needs; it is a plain value so reports are easy to test.
type Input struct {
	Loc   *time.Location
	Week  hours.Week
	Views []session.View
	Now   time.Time // when the report is written; with it, a note says when per-agent detail is incomplete
}

// detailNote explains that sessions are only known for the last 12 hours, when a report reaches further back.
func (in Input) detailNote(from int64) string {
	if !in.Now.IsZero() && from < in.Now.Add(-12*time.Hour).Unix() {
		return "\n_Per-agent detail is only kept for the last 12 hours; hours above are complete._\n"
	}
	return ""
}

func hm(min int) string { return fmt.Sprintf("%dh %02dm", min/60, min%60) }

func oneLine(s string, max int) string {
	s = strings.Join(strings.Fields(strings.SplitN(strings.TrimSpace(s), "\n\n", 2)[0]), " ")
	if r := []rune(s); len(r) > max {
		s = string(r[:max]) + "…"
	}
	return s
}

func dayBounds(day time.Time, loc *time.Location) (int64, int64) {
	d := day.In(loc)
	s := time.Date(d.Year(), d.Month(), d.Day(), 0, 0, 0, 0, loc)
	return s.Unix(), s.AddDate(0, 0, 1).Unix()
}

func sortedProjects(m map[string]int) []string {
	names := make([]string, 0, len(m))
	for p := range m {
		names = append(names, p)
	}
	sort.Slice(names, func(i, j int) bool {
		if m[names[i]] != m[names[j]] {
			return m[names[i]] > m[names[j]]
		}
		return names[i] < names[j]
	})
	return names
}

func title(v session.View) string {
	for _, s := range []string{v.Title, v.Prompt, v.Text} {
		if t := oneLine(s, 80); t != "" {
			return strings.TrimRight(t, ".")
		}
	}
	return "(untitled)"
}

// Daily reports one day: hours by project and, per project, what each agent did.
func Daily(day time.Time, in Input) string {
	d := day.In(in.Loc)
	from, to := dayBounds(d, in.Loc)
	var b strings.Builder
	fmt.Fprintf(&b, "# Daily report: %s\n\n", d.Format("Monday 2 January 2006"))
	var hd hours.Day
	for _, x := range in.Week.Days {
		if x.Date == d.Format("2006-01-02") {
			hd = x
		}
	}
	byProj := map[string][]session.View{}
	for _, v := range in.Views {
		if v.LastTS >= from && v.LastTS < to {
			byProj[v.Project] = append(byProj[v.Project], v)
		}
	}
	if hd.Total == 0 && len(byProj) == 0 {
		b.WriteString("No agent activity recorded this day.\n")
		b.WriteString(in.detailNote(from))
		return b.String()
	}
	names := sortedProjects(hd.Projects)
	fmt.Fprintf(&b, "Agent time %s across %d project%s.\n\n## Hours\n\n| Project | Agent time |\n|---|---:|\n", hm(hd.Total), len(names), plural(len(names)))
	for _, p := range names {
		fmt.Fprintf(&b, "| %s | %s |\n", p, hm(hd.Projects[p]))
	}
	b.WriteString("\n## What each agent did\n")
	b.WriteString(in.detailNote(from))
	projs := make([]string, 0, len(byProj))
	for p := range byProj {
		projs = append(projs, p)
	}
	sort.Strings(projs)
	for _, p := range projs {
		fmt.Fprintf(&b, "\n### %s\n\n", p)
		vs := byProj[p]
		sort.Slice(vs, func(i, j int) bool { return vs[i].FirstTS < vs[j].FirstTS })
		for _, v := range vs {
			b.WriteString(sessionLine(v))
		}
	}
	return b.String()
}

func plural(n int) string {
	if n == 1 {
		return ""
	}
	return "s"
}

func sessionLine(v session.View) string {
	state := "Done"
	switch v.Status {
	case session.Working:
		state = "Working now"
	case session.Waiting:
		state = "Waiting for you"
	case session.Idle:
		state = "Idle"
	}
	line := fmt.Sprintf("- **%s**: %s. %s, %d tool call%s", v.Agent, title(v), state, v.ToolCalls, plural(v.ToolCalls))
	if n := len(v.Files); n > 0 {
		line += fmt.Sprintf(", %d file%s changed", n, plural(n))
	}
	if v.CostUSD > 0 {
		line += fmt.Sprintf(", $%.2f", v.CostUSD)
	}
	line += ".\n"
	if n := len(v.Files); n > 0 {
		shown := v.Files
		more := ""
		if n > 5 {
			shown, more = v.Files[:5], fmt.Sprintf(" (+%d more)", n-5)
		}
		line += "  Files: " + strings.Join(shown, ", ") + more + "\n"
	}
	if t := oneLine(v.Text, 160); t != "" && v.Status != session.Working {
		line += "  Last message: " + t + "\n"
	}
	return line
}

// Weekly reports the current week from the hours store.
func Weekly(in Input) string {
	w := in.Week
	start, _ := time.ParseInLocation("2006-01-02", w.Start, in.Loc)
	var b strings.Builder
	fmt.Fprintf(&b, "# Weekly report: week of %s\n\n", start.Format("2 January 2006"))
	fmt.Fprintf(&b, "Agent time %s (%s outside your hours). Hands-on %s.\n\n## Hours by day\n\n| Day | Agent time |\n|---|---:|\n", hm(w.AgentMinutes), hm(w.OutsideMinutes), hm(w.HandsMinutes))
	for i, d := range w.Days {
		fmt.Fprintf(&b, "| %s | %s |\n", start.AddDate(0, 0, i).Format("Mon 2 Jan"), hm(d.Total))
	}
	from, _ := dayBounds(start, in.Loc)
	_, to := dayBounds(start.AddDate(0, 0, 6), in.Loc)
	count := map[string]int{}
	for _, v := range in.Views {
		if v.LastTS >= from && v.LastTS < to {
			count[v.Project]++
		}
	}
	b.WriteString("\n## Hours by project\n\n| Project | Agent time | Sessions |\n|---|---:|---:|\n")
	for _, p := range sortedProjects(w.Projects) {
		fmt.Fprintf(&b, "| %s | %s | %d |\n", p, hm(w.Projects[p]), count[p])
	}
	b.WriteString(in.detailNote(from))
	return b.String()
}
