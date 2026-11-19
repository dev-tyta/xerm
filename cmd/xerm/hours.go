package main

import (
	"encoding/json"
	"fmt"
	"io"
	"sort"
	"strings"

	"xerm/internal/hours"
	"xerm/internal/ipc"
)

func init() { commands["hours"] = hoursCmd }

func hm(min int) string { return fmt.Sprintf("%dh %02dm", min/60, min%60) }

// formatWeek renders a week as "text", "csv" or "md".
func formatWeek(w hours.Week, format string) string {
	names := make([]string, 0, len(w.Projects))
	for p := range w.Projects {
		names = append(names, p)
	}
	sort.Slice(names, func(i, j int) bool { return w.Projects[names[i]] > w.Projects[names[j]] })
	var b strings.Builder
	switch format {
	case "csv":
		b.WriteString("project,minutes\n")
		for _, p := range names {
			fmt.Fprintf(&b, "%q,%d\n", p, w.Projects[p])
		}
	case "md":
		fmt.Fprintf(&b, "# Week of %s\n\n| Project | Agent time |\n|---|---:|\n", w.Start)
		for _, p := range names {
			fmt.Fprintf(&b, "| %s | %s |\n", p, hm(w.Projects[p]))
		}
		fmt.Fprintf(&b, "\nTotal %s, of which %s outside your hours. Hands-on %s.\n", hm(w.AgentMinutes), hm(w.OutsideMinutes), hm(w.HandsMinutes))
	default:
		fmt.Fprintf(&b, "Week of %s: %s agent time, %s outside your hours, %s hands-on\n", w.Start, hm(w.AgentMinutes), hm(w.OutsideMinutes), hm(w.HandsMinutes))
		for _, p := range names {
			fmt.Fprintf(&b, "  %-24s %s\n", p, hm(w.Projects[p]))
		}
	}
	return b.String()
}

func hoursCmd(args []string, out, errw io.Writer) int {
	format := "text"
	for _, a := range args {
		switch a {
		case "--csv":
			format = "csv"
		case "--md":
			format = "md"
		case "--week":
		default:
			fmt.Fprintln(errw, "usage: xerm hours [--week] [--csv|--md]")
			return 2
		}
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm daemon is not running (start it: xerm daemon)")
		return 1
	}
	defer c.Close()
	raw, err := c.Call("hours.week", nil)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	var r struct {
		Week hours.Week `json:"week"`
	}
	if json.Unmarshal(raw, &r) != nil {
		fmt.Fprintln(errw, "xerm: unexpected reply")
		return 1
	}
	fmt.Fprint(out, formatWeek(r.Week, format))
	return 0
}
