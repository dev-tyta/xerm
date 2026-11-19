package main

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

const statusJSON = `{"session_id":"abc-123","rate_limits":{"five_hour":{"used_percentage":78,"resets_at":1800000000},"seven_day":{"used_percentage":41,"resets_at":1800500000}},"context_window":{"used_percentage":58},"cost":{"total_cost_usd":2.5}}`

func tapRun(t *testing.T, input string, args ...string) (stdout string, code int) {
	t.Helper()
	old := stdin
	stdin = strings.NewReader(input)
	defer func() { stdin = old }()
	var out, errw bytes.Buffer
	code = run(append([]string{"tap"}, args...), &out, &errw)
	return out.String(), code
}

func TestTapWritesLiveFileAtomically(t *testing.T) {
	data := t.TempDir()
	t.Setenv("XERM_DATA", data)
	if _, code := tapRun(t, statusJSON); code != 0 {
		t.Fatalf("code = %d", code)
	}
	b, err := os.ReadFile(filepath.Join(data, "live", "abc-123.json"))
	if err != nil {
		t.Fatal(err)
	}
	var m map[string]any
	if err := json.Unmarshal(b, &m); err != nil {
		t.Fatalf("live file not valid JSON: %v", err)
	}
	if m["five_hour_pct"].(float64) != 78 || m["seven_day_pct"].(float64) != 41 || m["context_pct"].(float64) != 58 || m["cost_usd"].(float64) != 2.5 {
		t.Fatalf("live = %v", m)
	}
	leftovers, _ := filepath.Glob(filepath.Join(data, "live", "*.tmp"))
	if len(leftovers) != 0 {
		t.Fatalf("temp files left: %v", leftovers)
	}
}

func TestTapPassesStdinToChainAndPrintsItsOutput(t *testing.T) {
	t.Setenv("XERM_DATA", t.TempDir())
	out, code := tapRun(t, statusJSON, "--chain", "cat")
	if code != 0 || out != statusJSON {
		t.Fatalf("code=%d out=%q", code, out)
	}
}

func TestTapExitsZeroWhenChainMissing(t *testing.T) { // Review Focus 5
	t.Setenv("XERM_DATA", t.TempDir())
	out, code := tapRun(t, statusJSON, "--chain", "definitely-not-a-real-command-xyz")
	if code != 0 {
		t.Fatalf("code = %d", code)
	}
	_ = out
}

func TestTapExitsZeroWhenXermWriteFails(t *testing.T) { // Review Focus 5
	blocker := filepath.Join(t.TempDir(), "file")
	os.WriteFile(blocker, []byte("x"), 0o644)
	t.Setenv("XERM_DATA", blocker) // a file, so creating <data>/live fails
	out, code := tapRun(t, statusJSON, "--chain", "cat")
	if code != 0 || out != statusJSON {
		t.Fatalf("status line must still render: code=%d out=%q", code, out)
	}
}

func TestTapIgnoresGarbageInput(t *testing.T) {
	t.Setenv("XERM_DATA", t.TempDir())
	if _, code := tapRun(t, "not json at all"); code != 0 {
		t.Fatalf("code = %d", code)
	}
}

func settingsFile(t *testing.T, content string) string {
	t.Helper()
	p := filepath.Join(t.TempDir(), "settings.json")
	if content != "" {
		os.WriteFile(p, []byte(content), 0o644)
	}
	t.Setenv("XERM_CLAUDE_SETTINGS", p)
	t.Setenv("XERM_DATA", t.TempDir())
	return p
}

func TestInstallRefusesMissingSettings(t *testing.T) { // Review Focus 4
	p := settingsFile(t, "")
	if _, code := tapRun(t, "", "install"); code == 0 {
		t.Fatal("install must refuse when settings.json is missing")
	}
	if _, err := os.Stat(p); err == nil {
		t.Fatal("install created settings.json")
	}
}

func TestInstallRefusesInvalidJSON(t *testing.T) { // Review Focus 4
	p := settingsFile(t, `{"statusLine": {oops`)
	if _, code := tapRun(t, "", "install"); code == 0 {
		t.Fatal("install must refuse invalid JSON")
	}
	b, _ := os.ReadFile(p)
	if string(b) != `{"statusLine": {oops` {
		t.Fatalf("file modified: %q", b)
	}
	if bak, _ := filepath.Glob(p + ".bak-*"); len(bak) != 0 {
		t.Fatalf("backup written for refused install: %v", bak)
	}
}

func TestInstallBacksUpAndWrapsExistingStatusLine(t *testing.T) {
	orig := `{"model":"x","statusLine":{"type":"command","command":"bash /h/caveman-statusline.sh"}}`
	p := settingsFile(t, orig)
	if _, code := tapRun(t, "", "install"); code != 0 {
		t.Fatalf("code = %d", code)
	}
	bak, _ := filepath.Glob(p + ".bak-*")
	if len(bak) != 1 {
		t.Fatalf("backups = %v", bak)
	}
	if b, _ := os.ReadFile(bak[0]); string(b) != orig {
		t.Fatalf("backup differs: %q", b)
	}
	var s map[string]any
	b, _ := os.ReadFile(p)
	json.Unmarshal(b, &s)
	cmd := s["statusLine"].(map[string]any)["command"].(string)
	if !strings.Contains(cmd, "xerm") || !strings.Contains(cmd, "tap") || !strings.Contains(cmd, "bash /h/caveman-statusline.sh") {
		t.Fatalf("command = %q", cmd)
	}
	if s["model"] != "x" {
		t.Fatal("other settings lost")
	}
}

func TestInstallWithoutExistingStatusLine(t *testing.T) {
	p := settingsFile(t, `{"model":"x"}`)
	if _, code := tapRun(t, "", "install"); code != 0 {
		t.Fatalf("code = %d", code)
	}
	var s map[string]any
	b, _ := os.ReadFile(p)
	json.Unmarshal(b, &s)
	cmd := s["statusLine"].(map[string]any)["command"].(string)
	if !strings.Contains(cmd, "tap") || strings.Contains(cmd, "--chain") {
		t.Fatalf("command = %q", cmd)
	}
}

func TestInstallIsIdempotent(t *testing.T) {
	p := settingsFile(t, `{"statusLine":{"type":"command","command":"bash /h/s.sh"}}`)
	tapRun(t, "", "install")
	first, _ := os.ReadFile(p)
	if _, code := tapRun(t, "", "install"); code != 0 {
		t.Fatal("second install failed")
	}
	second, _ := os.ReadFile(p)
	if string(first) != string(second) {
		t.Fatalf("second install changed the file:\n%s\n%s", first, second)
	}
}

func TestUninstallRestoresOriginal(t *testing.T) {
	p := settingsFile(t, `{"statusLine":{"type":"command","command":"bash /h/s.sh"}}`)
	tapRun(t, "", "install")
	if _, code := tapRun(t, "", "uninstall"); code != 0 {
		t.Fatalf("code = %d", code)
	}
	var s map[string]any
	b, _ := os.ReadFile(p)
	json.Unmarshal(b, &s)
	if got := s["statusLine"].(map[string]any)["command"]; got != "bash /h/s.sh" {
		t.Fatalf("restored command = %v", got)
	}
}

func TestUninstallRemovesStatusLineWhenThereWasNone(t *testing.T) {
	p := settingsFile(t, `{"model":"x"}`)
	tapRun(t, "", "install")
	tapRun(t, "", "uninstall")
	var s map[string]any
	b, _ := os.ReadFile(p)
	json.Unmarshal(b, &s)
	if _, ok := s["statusLine"]; ok {
		t.Fatalf("statusLine should be gone: %v", s)
	}
}

func TestWrapperFallsBackWhenBinaryMissing(t *testing.T) { // Review Focus 5
	cmd := wrapperCommand("/definitely/not/here/xerm", "echo hello-from-original")
	out, err := exec.Command("sh", "-c", cmd).Output()
	if err != nil || strings.TrimSpace(string(out)) != "hello-from-original" {
		t.Fatalf("out=%q err=%v: status line must still render when the xerm binary is gone", out, err)
	}
}

func TestWrapperCarriesMarker(t *testing.T) {
	if cmd := wrapperCommand("/x/xerm", "echo hi"); !strings.Contains(cmd, tapMarker) {
		t.Fatalf("cmd = %q", cmd)
	}
}

func TestInstallRefusesNonObjectStatusLine(t *testing.T) {
	orig := `{"statusLine":"just a string"}`
	p := settingsFile(t, orig)
	if _, code := tapRun(t, "", "install"); code == 0 {
		t.Fatal("install must refuse a non-object statusLine")
	}
	if b, _ := os.ReadFile(p); string(b) != orig {
		t.Fatalf("file modified: %q", b)
	}
}

func TestUninstallFallsBackToChainWhenOriginalFileMissing(t *testing.T) {
	p := settingsFile(t, `{"statusLine":{"type":"command","command":"bash /h/s.sh"}}`)
	tapRun(t, "", "install")
	os.Remove(origPath())
	if _, code := tapRun(t, "", "uninstall"); code != 0 {
		t.Fatalf("code = %d", code)
	}
	var s map[string]any
	b, _ := os.ReadFile(p)
	json.Unmarshal(b, &s)
	sl, ok := s["statusLine"].(map[string]any)
	if !ok || sl["command"] != "bash /h/s.sh" {
		t.Fatalf("original status line lost: %v", s["statusLine"])
	}
}

func TestInstallKeepsSymlinkAndMode(t *testing.T) {
	dir := t.TempDir()
	target := filepath.Join(dir, "real.json")
	os.WriteFile(target, []byte(`{"model":"x"}`), 0o644)
	link := filepath.Join(dir, "settings.json")
	os.Symlink(target, link)
	t.Setenv("XERM_CLAUDE_SETTINGS", link)
	t.Setenv("XERM_DATA", t.TempDir())
	if _, code := tapRun(t, "", "install"); code != 0 {
		t.Fatalf("code = %d", code)
	}
	if fi, err := os.Lstat(link); err != nil || fi.Mode()&os.ModeSymlink == 0 {
		t.Fatalf("symlink replaced by a regular file: %v", err)
	}
	if fi, _ := os.Stat(target); fi.Mode().Perm() != 0o644 {
		t.Fatalf("mode changed to %v", fi.Mode().Perm())
	}
	if b, _ := os.ReadFile(target); !strings.Contains(string(b), "statusLine") {
		t.Fatalf("target not updated: %s", b)
	}
}

func TestEachSettingsFileKeepsItsOwnOriginal(t *testing.T) { // two accounts must not overwrite each other's backup
	data := t.TempDir()
	t.Setenv("XERM_DATA", data)
	a, b := filepath.Join(t.TempDir(), "a.json"), filepath.Join(t.TempDir(), "b.json")
	os.WriteFile(a, []byte(`{"statusLine":{"type":"command","command":"echo A"}}`), 0o600)
	os.WriteFile(b, []byte(`{"statusLine":{"type":"command","command":"echo B"}}`), 0o600)
	t.Setenv("XERM_CLAUDE_SETTINGS", a)
	tapRun(t, "", "install")
	t.Setenv("XERM_CLAUDE_SETTINGS", b)
	tapRun(t, "", "install")
	os.Remove(origPath()) // B's backup lost: B must still restore from its wrapper...
	t.Setenv("XERM_CLAUDE_SETTINGS", a)
	tapRun(t, "", "uninstall") // ...and A must restore from its OWN backup, untouched by B
	got, _ := os.ReadFile(a)
	if !strings.Contains(string(got), "echo A") || strings.Contains(string(got), "echo B") {
		t.Fatalf("a.json = %s", got)
	}
}
