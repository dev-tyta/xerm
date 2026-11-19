package main

import (
	"bytes"
	"crypto/sha1"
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
		l.ConfigDir = os.Getenv("CLAUDE_CONFIG_DIR")
		_ = usage.WriteLive(filepath.Join(dataDir(), "live"), l)
	}
	if chain != "" {
		shell := "sh"
		if p, err := exec.LookPath("bash"); err == nil {
			shell = p // status lines are often written for bash
		}
		c := exec.Command(shell, "-c", chain)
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

// saveSettings writes the new settings next to a timestamped backup. A symlinked settings.json is
// followed (the link is kept) and the file's permissions are preserved.
func saveSettings(path string, raw map[string]json.RawMessage, orig []byte) error {
	real, err := filepath.EvalSymlinks(path)
	if err != nil {
		return err
	}
	mode := os.FileMode(0o600)
	if fi, err := os.Stat(real); err == nil {
		mode = fi.Mode().Perm()
	}
	backup := fmt.Sprintf("%s.bak-xerm-%d", real, time.Now().Unix())
	if err := os.WriteFile(backup, orig, 0o600); err != nil {
		return err
	}
	b, err := json.MarshalIndent(raw, "", "  ")
	if err != nil {
		return err
	}
	tmp := real + ".xerm-tmp"
	if err := os.WriteFile(tmp, append(b, '\n'), mode); err != nil {
		return err
	}
	if err := os.Chmod(tmp, mode); err != nil {
		return err
	}
	return os.Rename(tmp, real)
}

// wrapperCommand is the status-line command: run `xerm tap` when the binary exists, otherwise run the
// original command directly so the status line never goes blank.
func wrapperCommand(exe, orig string) string {
	q := shQuote(exe)
	if orig == "" {
		return "if [ -x " + q + " ]; then " + q + " tap; fi # " + tapMarker
	}
	return "if [ -x " + q + " ]; then " + q + " tap --chain " + shQuote(orig) + "; else " + orig + "; fi # " + tapMarker
}

// chainFromWrapper recovers the original command from a wrapper written by wrapperCommand (or by the
// earlier `<exe> tap --chain '<orig>'` form).
func chainFromWrapper(cmd string) (string, bool) {
	i := strings.Index(cmd, " tap --chain '")
	if i < 0 {
		return "", false
	}
	s := cmd[i+len(" tap --chain "):]
	var out strings.Builder
	for j := 1; j < len(s); j++ { // s[0] is the opening quote
		if s[j] == '\'' {
			if strings.HasPrefix(s[j:], `'\''`) {
				out.WriteByte('\'')
				j += 3
				continue
			}
			return out.String(), true
		}
		out.WriteByte(s[j])
	}
	return "", false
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
		if err := json.Unmarshal(cur, &sl); err != nil || sl == nil {
			fmt.Fprintln(errw, "xerm: statusLine in settings.json is not an object (nothing changed)")
			return 1
		}
		if c, _ := sl["command"].(string); strings.Contains(c, tapMarker) {
			fmt.Fprintln(out, "usage tap already installed")
			return 0
		}
	}
	exe, err := os.Executable()
	if err != nil {
		exe = "xerm"
	}
	origCmd := ""
	prev := originalStatusLine{}
	if sl != nil {
		prev.Had, prev.StatusLine = true, raw["statusLine"]
		origCmd, _ = sl["command"].(string)
	}
	cmd := wrapperCommand(exe, origCmd)
	if sl == nil {
		sl = map[string]any{"type": "command"}
	}
	sl["command"] = cmd
	nb, _ := json.Marshal(sl)
	raw["statusLine"] = nb

	if err := saveSettings(path, raw, orig); err != nil {
		fmt.Fprintln(errw, "xerm: could not update settings:", err)
		return 1
	}
	if err := os.MkdirAll(dataDir(), 0o700); err == nil { // only after the settings write succeeded
		if pb, err := json.Marshal(prev); err == nil {
			_ = os.WriteFile(origPath(), pb, 0o600)
		}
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
	if b, err := os.ReadFile(origPath()); err == nil {
		_ = json.Unmarshal(b, &prev)
	}
	if !prev.Had {
		// No saved original: recover it from the wrapper itself rather than deleting the status line.
		if c, _ := sl["command"].(string); c != "" {
			if chain, ok := chainFromWrapper(c); ok {
				restored := map[string]any{}
				for k, v := range sl {
					restored[k] = v
				}
				restored["command"] = chain
				if nb, err := json.Marshal(restored); err == nil {
					prev.Had, prev.StatusLine = true, nb
				}
			}
		}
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

// origPath is where the original status line of the current settings file is remembered. Each Claude
// account has its own settings file, so each gets its own backup (the default account keeps the old name).
func origPath() string {
	home, _ := os.UserHomeDir()
	if sp := settingsPath(); sp != filepath.Join(home, ".claude", "settings.json") && os.Getenv("XERM_CLAUDE_SETTINGS") != "" {
		sum := sha1.Sum([]byte(sp))
		return filepath.Join(dataDir(), fmt.Sprintf("tap-original-%x.json", sum[:4]))
	}
	return filepath.Join(dataDir(), "tap-original.json")
}
