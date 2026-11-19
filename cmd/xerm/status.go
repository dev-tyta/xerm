package main

import (
	"fmt"
	"io"
	"strings"

	"xerm/internal/ipc"
	"xerm/internal/session"
)

func init() { commands["status"] = statusCmd }

const notRunning = "xerm daemon not running (start it: systemctl --user start xerm, or run: xerm daemon)"

func statusCmd(args []string, out, errw io.Writer) int {
	short := false
	for _, a := range args {
		if a == "--short" {
			short = true
		}
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		if short {
			fmt.Fprintln(out, "xerm not running")
		} else {
			fmt.Fprintln(errw, notRunning)
		}
		return 1
	}
	defer c.Close()
	r, err := c.Status()
	if err != nil {
		fmt.Fprintln(errw, "xerm: could not read status:", err)
		return 1
	}
	if short {
		fmt.Fprintf(out, "Agents ▶%d ⚠%d ✔%d\n", r.Counts.Working, r.Counts.Waiting, r.Counts.Done)
		return 0
	}
	fmt.Fprintf(out, "%d working · %d need you · %d done · %d idle\n\n", r.Counts.Working, r.Counts.Waiting, r.Counts.Done, r.Counts.Idle)
	glyph := map[session.Status]string{session.Working: "▶", session.Waiting: "⚠", session.Done: "✔", session.Idle: "·"}
	for _, v := range r.Sessions {
		now := ""
		if v.Now != nil {
			now = "  " + v.Now.Summary
		}
		fmt.Fprintf(out, "%s %-22s %-8s %s%s\n", glyph[v.Status], v.Project, v.Status, ago(v.AgeSec), now)
	}
	if r.Sys != nil && r.Sys.Slow != nil {
		fmt.Fprintf(out, "\nSlow: %s\n", r.Sys.Slow.Detail)
	}
	return 0
}

func ago(sec int) string {
	switch {
	case sec < 60:
		return fmt.Sprintf("%ds ago", sec)
	case sec < 3600:
		return fmt.Sprintf("%dm ago", sec/60)
	}
	return strings.TrimSpace(fmt.Sprintf("%dh%02dm ago", sec/3600, sec%3600/60))
}
