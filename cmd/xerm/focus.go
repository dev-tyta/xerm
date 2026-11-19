package main

import (
	"fmt"
	"io"
	"os/exec"
)

func init() { commands["focus"] = focusCmd }

// focuser is how `xerm focus` reaches the window (a fake in tests).
type focuser interface {
	// Activate raises the running window (D-Bus name dev.xerm.Window); it errors when none is running.
	Activate(agent string) error
	// Exec starts a new window process, detached.
	Exec(agent string) error
}

type sysFocus struct{}

const (
	uiName  = "dev.xerm.Window"
	uiPath  = "/dev/xerm/Window"
	uiIface = "org.freedesktop.Application"
)

func (sysFocus) Activate(agent string) error {
	args := []string{"call", "--session", "--dest", uiName, "--object-path", uiPath}
	if agent == "" {
		args = append(args, "--method", uiIface+".Activate", "{}")
	} else {
		args = append(args, "--method", uiIface+".ActivateAction", "show-agent", "[<'"+agent+"'>]", "{}")
	}
	return exec.Command("gdbus", args...).Run()
}

func (sysFocus) Exec(agent string) error {
	args := []string{}
	if agent != "" {
		args = append(args, "--agent", agent)
	}
	c := exec.Command("xerm-ui", args...)
	if err := c.Start(); err != nil {
		return err
	}
	go func() { _ = c.Wait() }()
	return nil
}

func focusCmd(args []string, out, errw io.Writer) int { return focusWith(sysFocus{}, args, out, errw) }

func focusWith(f focuser, args []string, out, errw io.Writer) int {
	agent := ""
	for i := 0; i < len(args); i++ {
		if args[i] == "--agent" && i+1 < len(args) {
			agent = args[i+1]
		}
	}
	if !safeAgentID(agent) {
		fmt.Fprintln(errw, "xerm: invalid agent id")
		return 2
	}
	if f.Activate(agent) == nil {
		return 0
	}
	if err := f.Exec(agent); err != nil {
		fmt.Fprintln(errw, "xerm: could not start xerm-ui:", err)
		return 1
	}
	return 0
}

// safeAgentID keeps the id inert inside the D-Bus argument string.
func safeAgentID(s string) bool {
	for _, r := range s {
		if !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || r == '-' || r == '_' || r == '.') {
			return false
		}
	}
	return len(s) <= 80
}
