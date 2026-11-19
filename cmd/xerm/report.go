package main

import (
	"encoding/json"
	"fmt"
	"io"

	"xerm/internal/ipc"
)

func init() { commands["report"] = reportCmd }

// reportCmd prints the daily (default) or weekly report as Markdown.
func reportCmd(args []string, out, errw io.Writer) int {
	arg := map[string]string{"period": "day"}
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--week":
			arg["period"] = "week"
		case "--date":
			if i+1 >= len(args) {
				fmt.Fprintln(errw, "usage: xerm report [--week | --date YYYY-MM-DD]")
				return 2
			}
			arg["date"] = args[i+1]
			i++
		default:
			fmt.Fprintln(errw, "usage: xerm report [--week | --date YYYY-MM-DD]")
			return 2
		}
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm daemon is not running (start it: xerm daemon)")
		return 1
	}
	defer c.Close()
	raw, err := c.Call("report.get", arg)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	var r struct {
		Markdown string `json:"markdown"`
	}
	if json.Unmarshal(raw, &r) != nil {
		fmt.Fprintln(errw, "xerm: unexpected reply")
		return 1
	}
	fmt.Fprint(out, r.Markdown)
	return 0
}
