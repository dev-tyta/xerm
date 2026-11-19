package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"path/filepath"

	"xerm/internal/ipc"
	"xerm/internal/tasks"
)

func init() { commands["task"] = taskCmd }

const taskUsage = `usage: xerm task add --title T --prompt P --project DIR [--done-when X] [--mode plan]
       xerm task list | queue ID | approve ID | cancel ID
`

func taskCmd(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(errw, taskUsage)
		return 2
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm daemon is not running (start it: xerm daemon)")
		return 1
	}
	defer c.Close()
	var op string
	var payload any
	switch args[0] {
	case "add":
		fs := flag.NewFlagSet("add", flag.ContinueOnError)
		fs.SetOutput(errw)
		t := tasks.Task{}
		fs.StringVar(&t.Title, "title", "", "")
		fs.StringVar(&t.Prompt, "prompt", "", "")
		fs.StringVar(&t.Project, "project", "", "")
		fs.StringVar(&t.DoneWhen, "done-when", "", "")
		fs.StringVar(&t.Mode, "mode", "", "")
		if fs.Parse(args[1:]) != nil {
			return 2
		}
		if t.Project != "" {
			t.Project, _ = filepath.Abs(t.Project)
		}
		op, payload = "task.add", t
	case "list":
		op = "task.list"
	case "queue", "approve", "cancel":
		if len(args) != 2 {
			fmt.Fprint(errw, taskUsage)
			return 2
		}
		op, payload = "task."+args[0], map[string]string{"id": args[1]}
	default:
		fmt.Fprint(errw, taskUsage)
		return 2
	}
	raw, err := c.Call(op, payload)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	if op != "task.list" {
		var t tasks.Task
		_ = json.Unmarshal(raw, &t)
		fmt.Fprintf(out, "%s  %s  %s\n", t.ID, t.State, t.Title)
		return 0
	}
	var l struct {
		Tasks    []tasks.Task `json:"tasks"`
		Capacity int          `json:"capacity"`
	}
	_ = json.Unmarshal(raw, &l)
	for _, t := range l.Tasks {
		fmt.Fprintf(out, "%-14s %-9s %s\n", t.ID, t.State, t.Title)
	}
	fmt.Fprintf(out, "room for %d more agent(s)\n", l.Capacity)
	return 0
}
