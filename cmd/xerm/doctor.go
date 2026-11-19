package main

import (
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"xerm/internal/ipc"
)

func init() { commands["doctor"] = doctorCmd }

func doctorCmd(args []string, out, errw io.Writer) int {
	home, _ := os.UserHomeDir()
	bad := 0
	check := func(name string, ok bool, hint string) {
		mark := "ok  "
		if !ok {
			mark = "FAIL"
			bad++
		}
		line := fmt.Sprintf("%s %s", mark, name)
		if !ok && hint != "" {
			line += " — " + hint
		}
		fmt.Fprintln(out, line)
	}

	c, err := ipc.Dial(ipc.DefaultSocket())
	if c != nil {
		c.Close()
	}
	check("daemon reachable", err == nil, "systemctl --user start xerm")
	_, err = os.ReadDir(filepath.Join(home, ".claude", "projects"))
	check("agent transcripts readable (~/.claude/projects)", err == nil, "run Claude Code once")
	_, err = exec.LookPath("tmux")
	check("tmux installed", err == nil, "sudo apt install tmux")
	_, err = exec.LookPath("notify-send")
	check("notify-send installed", err == nil, "sudo apt install libnotify-bin")
	cfg, _ := os.ReadFile(filepath.Join(home, ".wakatime.cfg"))
	check("WakaTime key present (optional)", strings.Contains(string(cfg), "api_key"), "")
	set, _ := os.ReadFile(filepath.Join(home, ".claude", "settings.json"))
	check("usage tap installed (limit warnings)", strings.Contains(string(set), "xerm-tap"), "xerm tap install")
	if bad > 0 {
		return 1
	}
	return 0
}
