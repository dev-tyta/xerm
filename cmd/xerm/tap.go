package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"xerm/internal/usage"
)

// stdin is replaceable in tests.
var stdin io.Reader = os.Stdin

// tapMarker identifies a status-line command written by `xerm tap install`.
const tapMarker = "xerm-tap"

func init() { commands["tap"] = tapCmd }

func dataDir() string {
	if d := os.Getenv("XERM_DATA"); d != "" {
		return d
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".local", "share", "xerm")
}

func settingsPath() string {
	if p := os.Getenv("XERM_CLAUDE_SETTINGS"); p != "" {
		return p
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".claude", "settings.json")
}

func tapCmd(args []string, out, errw io.Writer) int {
	if len(args) > 0 {
		switch args[0] {
		case "install":
			return tapInstall(out, errw)
		case "uninstall":
			return tapUninstall(out, errw)
		}
	}
	chain := ""
	for i := 0; i < len(args); i++ {
		if args[i] == "--chain" && i+1 < len(args) {
			chain = args[i+1]
		}
	}
	// The status line must always render: nothing below may fail the command.
	data, _ := io.ReadAll(io.LimitReader(stdin, 1<<20))
	if l, ok := usage.ParseStatusLine(data); ok {
		_ = usage.WriteLive(filepath.Join(dataDir(), "live"), l)
	}
	if chain != "" {
		c := exec.Command("sh", "-c", chain)
		c.Stdin = bytes.NewReader(data)
		c.Stdout = out
		_ = c.Run()
	}
	return 0
}

func shQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

func loadSettings(errw io.Writer) (path string, raw map[string]json.RawMessage, orig []byte, ok bool) {
	path = settingsPath()
	orig, err := os.ReadFile(path)
	if err != nil {
		fmt.Fprintf(errw, "xerm: cannot read %s: %v (nothing changed)\n", path, err)
		return path, nil, nil, false
	}
	if err := json.Unmarshal(orig, &raw); err != nil || raw == nil {
		fmt.Fprintf(errw, "xerm: %s is not valid JSON (nothing changed)\n", path)
		return path, nil, nil, false
	}
	return path, raw, orig, true
}

func saveSettings(path string, raw map[string]json.RawMessage, orig []byte) error {
	backup := fmt.Sprintf("%s.bak-xerm-%d", path, time.Now().Unix())
	if err := os.WriteFile(backup, orig, 0o600); err != nil {
		return err
	}
	b, err := json.MarshalIndent(raw, "", "  ")
	if err != nil {
		return err
	}
	tmp := path + ".xerm-tmp"
	if err := os.WriteFile(tmp, append(b, '\n'), 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

type originalStatusLine struct {
	Had        bool            `json:"had_status_line"`
	StatusLine json.RawMessage `json:"status_line,omitempty"`
}

func tapInstall(out, errw io.Writer) int {
	path, raw, orig, ok := loadSettings(errw)
	if !ok {
		return 1
	}
	var sl map[string]any
	if cur, has := raw["statusLine"]; has {
		_ = json.Unmarshal(cur, &sl)
		if c, _ := sl["command"].(string); strings.Contains(c, tapMarker) {
			fmt.Fprintln(out, "usage tap already installed")
			return 0
		}
	}
	exe, err := os.Executable()
	if err != nil {
		exe = "xerm"
	}
	cmd := shQuote(exe) + " tap"
	prev := originalStatusLine{}
	if sl != nil {
		prev.Had, prev.StatusLine = true, raw["statusLine"]
		if c, _ := sl["command"].(string); c != "" {
			cmd += " --chain " + shQuote(c)
		}
	}
	cmd += " # " + tapMarker
	if sl == nil {
		sl = map[string]any{"type": "command"}
	}
	sl["command"] = cmd
	nb, _ := json.Marshal(sl)
	raw["statusLine"] = nb

	if err := os.MkdirAll(dataDir(), 0o755); err == nil {
		if pb, err := json.Marshal(prev); err == nil {
			_ = os.WriteFile(filepath.Join(dataDir(), "tap-original.json"), pb, 0o600)
		}
	}
	if err := saveSettings(path, raw, orig); err != nil {
		fmt.Fprintln(errw, "xerm: could not update settings:", err)
		return 1
	}
	fmt.Fprintln(out, "usage tap installed; backup saved next to settings.json")
	return 0
}

func tapUninstall(out, errw io.Writer) int {
	path, raw, orig, ok := loadSettings(errw)
	if !ok {
		return 1
	}
	var sl map[string]any
	if cur, has := raw["statusLine"]; has {
		_ = json.Unmarshal(cur, &sl)
	}
	if c, _ := sl["command"].(string); !strings.Contains(c, tapMarker) {
		fmt.Fprintln(out, "usage tap is not installed")
		return 0
	}
	var prev originalStatusLine
	if b, err := os.ReadFile(filepath.Join(dataDir(), "tap-original.json")); err == nil {
		_ = json.Unmarshal(b, &prev)
	}
	if prev.Had && len(prev.StatusLine) > 0 {
		raw["statusLine"] = prev.StatusLine
	} else {
		delete(raw, "statusLine")
	}
	if err := saveSettings(path, raw, orig); err != nil {
		fmt.Fprintln(errw, "xerm: could not update settings:", err)
		return 1
	}
	fmt.Fprintln(out, "usage tap removed")
	return 0
}
