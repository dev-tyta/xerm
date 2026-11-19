package main

import (
	"fmt"
	"io"
	"strings"
	"time"

	"xerm/internal/handoff"
	"xerm/internal/ipc"
	"xerm/internal/session"
)

func init() { commands["handoff"] = handoffCmd }

// pick finds the newest session whose id starts with target or whose project equals it.
func pick(views []session.View, target string) (session.View, bool) {
	best, found := session.View{}, false
	for _, v := range views {
		if v.Project == target || strings.HasPrefix(v.SID, target) {
			if !found || v.AgeSec < best.AgeSec {
				best, found = v, true
			}
		}
	}
	return best, found
}

func handoffCmd(args []string, out, errw io.Writer) int {
	target, write := "", false
	for _, a := range args {
		if a == "--write" {
			write = true
		} else if target == "" {
			target = a
		}
	}
	if target == "" {
		fmt.Fprintln(errw, "usage: xerm handoff <session-id|project> [--write]")
		return 2
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, notRunning)
		return 1
	}
	defer c.Close()
	r, err := c.Status()
	if err != nil {
		fmt.Fprintln(errw, "xerm: could not read status:", err)
		return 1
	}
	v, ok := pick(r.Sessions, target)
	if !ok {
		fmt.Fprintf(errw, "xerm: no session matches %q\n", target)
		return 1
	}
	doc := handoff.Build(v, handoff.Git(v.CWD), time.Now())
	if !write {
		fmt.Fprint(out, doc)
		return 0
	}
	path, err := handoff.Write(v.CWD, doc)
	if err != nil {
		fmt.Fprintln(errw, "xerm: could not write handoff:", err)
		return 1
	}
	fmt.Fprintln(out, path)
	return 0
}
