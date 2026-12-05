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

// sessionKind says which display system the session uses: "x11", "wayland" or "" when it cannot tell.
// XDG_SESSION_TYPE wins; the display variables decide when it is missing (a Wayland session with Xwayland sets both).
func sessionKind(getenv func(string) string) string {
	switch strings.ToLower(getenv("XDG_SESSION_TYPE")) {
	case "x11":
		return "x11"
	case "wayland":
		return "wayland"
	}
	switch {
	case getenv("WAYLAND_DISPLAY") != "":
		return "wayland"
	case getenv("DISPLAY") != "":
		return "x11"
	}
	return ""
}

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
	switch sessionKind(os.Getenv) {
	case "x11":
		fmt.Fprintln(out, "ok   display is X11: the Chromium browser opens inside the xerm window")
	case "wayland":
		fmt.Fprintln(out, "note display is Wayland: xerm uses its built-in browser, because Chromium can only be embedded on X11")
	default:
		fmt.Fprintln(out, "note display not detected (no DISPLAY or WAYLAND_DISPLAY): run doctor from your desktop session")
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
