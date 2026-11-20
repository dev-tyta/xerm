package launcher

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/tasks"
)

type fakeRun struct {
	calls    [][]string
	existing map[string]bool
	failNew  bool
	dead     bool
	noServer bool
}

func (f *fakeRun) Output(name string, args ...string) ([]byte, error) {
	f.calls = append(f.calls, append([]string{name}, args...))
	if name == "tmux" && len(args) > 0 && args[0] == "list-sessions" && f.noServer {
		return nil, errors.New("no server running")
	}
	if name == "tmux" && len(args) > 0 && args[0] == "has-session" {
		if f.existing[args[2]] {
			return nil, nil
		}
		return nil, errors.New("no session")
	}
	if name == "tmux" && len(args) > 0 && args[0] == "new-session" && f.failNew {
		return nil, errors.New("tmux failed")
	}
	if name == "tmux" && len(args) > 0 && args[0] == "list-panes" {
		if f.dead {
			return []byte("1\n"), nil
		}
		return []byte("0\n"), nil
	}
	return nil, nil
}

func newLauncher(t *testing.T, free int) (*Launcher, *fakeRun, string) {
	t.Helper()
	dir := t.TempDir()
	home := t.TempDir() // hermetic: a fake claude in a fake home, whatever is installed on this machine
	fakeBin(t, home, ".local/bin/claude")
	t.Setenv("HOME", home)
	t.Setenv("PATH", "/usr/bin:/bin")
	f := &fakeRun{existing: map[string]bool{}}
	l := &Launcher{Run: f, Registry: filepath.Join(t.TempDir(), "panes.json"), FreeMB: func() int { return free }, FloorMB: 800,
		NewID: func() string { return "11111111-2222-4333-8444-555555555555" }, Wait: time.Nanosecond}
	return l, f, dir
}

func newCall(f *fakeRun) []string {
	for _, c := range f.calls {
		if len(c) > 1 && c[1] == "new-session" {
			return c
		}
	}
	return nil
}

func TestBuildsExactArgv(t *testing.T) {
	t.Setenv("XERM_STYLE", "off") // exact argv without the style prompt
	for _, k := range []string{"DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"} {
		t.Setenv(k, "")
	}
	l, f, dir := newLauncher(t, 4000)
	res, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "do the thing", Project: dir, Agent: "claude", Mode: "plan", MemMB: 1000, DoneWhen: "tests pass"})
	if err != nil {
		t.Fatal(err)
	}
	c := newCall(f)
	want := []string{"tmux", "new-session", "-d", "-s", res.Tmux, "-c", dir, "-e", "SUBLIME_AGENT=claude", "-e", "XERM_AGENT=claude", "-e", "XERM_SESSION=11111111-2222-4333-8444-555555555555", "-e", "PATH=" + PanePath(),
		c[idx(c, "--user")-1], "--user", "--scope", "-p", "MemoryHigh=1000M", "-p", "MemoryMax=1250M", "-p", "MemorySwapMax=0", "--",
		c[idx(c, "--session-id")-1], "--session-id", "11111111-2222-4333-8444-555555555555", "--permission-mode", "plan", "--", c[len(c)-1]}
	if strings.Join(c, "\x00") != strings.Join(want, "\x00") {
		t.Fatalf("argv:\n got  %q\n want %q", c, want)
	}
	if !strings.HasPrefix(res.Tmux, "sub-claude-") || res.SessionID != "11111111-2222-4333-8444-555555555555" {
		t.Fatalf("res = %+v", res)
	}
}

func TestPromptIncludesDoneWhen(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "do the thing", Project: dir, DoneWhen: "all tests pass", FirstSkill: "tdd"})
	c := newCall(f)
	p := c[len(c)-1]
	for _, s := range []string{"do the thing", "Done when: all tests pass", "tdd"} {
		if !strings.Contains(p, s) {
			t.Errorf("prompt %q lacks %q", p, s)
		}
	}
}

func TestRefusesWhenBelowFreeRAMFloor(t *testing.T) {
	l, f, dir := newLauncher(t, 1000) // 1000 - 800 floor < 900 default agent
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir}); err == nil || !strings.Contains(err.Error(), "memory") {
		t.Fatalf("err = %v", err)
	}
	if newCall(f) != nil {
		t.Fatal("started anyway")
	}
}

func TestSessionNameAvoidsCollisionsAndIsSafe(t *testing.T) {
	l, f, _ := newLauncher(t, 4000)
	dir := filepath.Join(t.TempDir(), "my.proj:v2")
	os.MkdirAll(dir, 0o755)
	f.existing["sub-claude-my_proj_v2-1"] = true
	res, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir})
	if err != nil || res.Tmux != "sub-claude-my_proj_v2-2" {
		t.Fatalf("res=%+v err=%v", res, err)
	}
}

func TestRegistersPaneByNewSessionID(t *testing.T) {
	l, _, dir := newLauncher(t, 4000)
	res, _ := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir})
	b, err := os.ReadFile(l.Registry)
	if err != nil {
		t.Fatal(err)
	}
	var reg struct {
		Panes []struct{ Tmux, CWD, SID string }
	}
	json.Unmarshal(b, &reg)
	if len(reg.Panes) != 1 || reg.Panes[0].SID != res.SessionID || reg.Panes[0].Tmux != res.Tmux {
		t.Fatalf("registry = %s", b)
	}
	l.Launch(tasks.Task{ID: "t2", Title: "x", Prompt: "p", Project: dir})
	b, _ = os.ReadFile(l.Registry)
	json.Unmarshal(b, &reg)
	if len(reg.Panes) != 2 {
		t.Fatalf("second launch dropped the first entry: %s", b)
	}
}

func TestRejectsUnsafeInputs(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	for _, bad := range []tasks.Task{
		{ID: "a", Title: "x", Prompt: "p", Project: filepath.Join(dir, "missing")},
		{ID: "b", Title: "x", Prompt: "p", Project: dir, Mode: "bypassPermissions --dangerously"},
		{ID: "c", Title: "x", Prompt: "p", Project: dir, Agent: "evil; rm -rf /"},
		{ID: "d", Title: "x", Prompt: "p", Project: dir, MemMB: -5},
	} {
		if _, err := l.Launch(bad); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
	if newCall(f) != nil {
		t.Fatal("started with unsafe input")
	}
}

func TestPromptStartingWithDashIsNotAFlag(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "--dangerously-skip-permissions", Project: dir})
	c := newCall(f)
	if c[len(c)-2] != "--" {
		t.Fatalf("prompt not preceded by --: %q", c)
	}
}

func TestTmuxFailureIsReportedAndNotRegistered(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	f.failNew = true
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir}); err == nil {
		t.Fatal("expected error")
	}
	if _, err := os.Stat(l.Registry); err == nil {
		t.Fatal("registered a pane that never started")
	}
}

func idx(c []string, s string) int {
	for i, x := range c {
		if x == s {
			return i
		}
	}
	return -1
}

func TestEmptyPromptStartsAnInteractiveSession(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir}); err != nil {
		t.Fatal(err)
	}
	c := newCall(f)
	if c[len(c)-1] == "--" || strings.Contains(strings.Join(c, " "), " -- ") && c[len(c)-2] == "--" {
		t.Fatalf("a prompt argument was passed: %q", c)
	}
}

func TestDeadAgentIsNotRecordedAsRunning(t *testing.T) { // review I7
	l, f, dir := newLauncher(t, 4000)
	f.dead = true
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir}); err == nil || !strings.Contains(err.Error(), "exited") {
		t.Fatalf("err = %v", err)
	}
	if _, err := os.Stat(l.Registry); err == nil {
		t.Fatal("registered an agent that died")
	}
	killed := false
	for _, c := range f.calls {
		if len(c) > 1 && c[1] == "kill-session" {
			killed = true
		}
	}
	if !killed {
		t.Fatal("dead session was left behind")
	}
}

func TestResumeContinuesAnExistingSession(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	res, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir, Resume: "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"})
	if err != nil {
		t.Fatal(err)
	}
	c := newCall(f)
	i := idx(c, "--resume")
	if i < 0 || c[i+1] != "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee" || idx(c, "--session-id") >= 0 || res.SessionID != "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee" {
		t.Fatalf("argv = %q res = %+v", c, res)
	}
}

func TestResumeIDIsValidated(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir, Resume: "x; rm -rf /"}); err == nil {
		t.Fatal("accepted a junk session id")
	}
	if newCall(f) != nil {
		t.Fatal("started with junk id")
	}
}

func TestAccountFolderAndNameAreExportedToTheSession(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	cfg := filepath.Join(t.TempDir(), ".claude-work")
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir, ConfigDir: cfg, Account: "Work"}); err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(newCall(f), " ")
	if !strings.Contains(joined, "-e CLAUDE_CONFIG_DIR="+cfg) || !strings.Contains(joined, "-e XERM_ACCOUNT=Work") {
		t.Fatalf("argv = %s", joined)
	}
}

func TestRelativeOrTraversingAccountFolderIsRefused(t *testing.T) {
	l, _, dir := newLauncher(t, 4000)
	for _, bad := range []string{"rel/dir", "/home/u/../etc"} {
		if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir, ConfigDir: bad}); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func fakeBin(t *testing.T, home, rel string) string {
	t.Helper()
	p := filepath.Join(home, rel)
	os.MkdirAll(filepath.Dir(p), 0o755)
	os.WriteFile(p, []byte("#!/bin/sh\n"), 0o755)
	return p
}

func TestClaudeIsFoundEvenWhenTheServicePathLacksIt(t *testing.T) { // systemd user services have a bare PATH
	home := t.TempDir()
	want := fakeBin(t, home, ".local/bin/claude")
	t.Setenv("HOME", home)
	t.Setenv("PATH", "/usr/bin:/bin")
	if got := FindBinary("claude"); got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
	if got := FindBinary("definitely-not-installed-xyz"); got != "" {
		t.Fatalf("got %q for a missing binary", got)
	}
}

func TestNvmAndNpmGlobalLocationsAreSearchedToo(t *testing.T) {
	home := t.TempDir()
	want := fakeBin(t, home, ".nvm/versions/node/v24.1.0/bin/claude")
	t.Setenv("HOME", home)
	t.Setenv("PATH", "/usr/bin:/bin")
	if got := FindBinary("claude"); got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestPanePathIncludesTheUsersBinDirs(t *testing.T) {
	home := t.TempDir()
	fakeBin(t, home, ".local/bin/claude")
	fakeBin(t, home, ".nvm/versions/node/v24.1.0/bin/node")
	t.Setenv("HOME", home)
	t.Setenv("PATH", "/usr/bin:/bin")
	p := PanePath()
	for _, want := range []string{filepath.Join(home, ".local/bin"), filepath.Join(home, ".nvm/versions/node/v24.1.0/bin"), "/usr/bin"} {
		if !strings.Contains(":"+p+":", ":"+want+":") {
			t.Fatalf("PanePath %q lacks %s", p, want)
		}
	}
}

func TestLaunchPassesAnAbsoluteClaudeAndAPathToTheSession(t *testing.T) {
	l, f, dir := newLauncher(t, 4000) // a bare PATH and a claude that only exists under ~/.local/bin
	want := FindBinary("claude")
	if want == "" || !filepath.IsAbs(want) {
		t.Fatalf("test setup: claude not found (%q)", want)
	}
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir}); err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(newCall(f), " ")
	if !strings.Contains(joined, " "+want+" ") || !strings.Contains(joined, "-e PATH=") {
		t.Fatalf("argv = %s", joined)
	}
}

func TestMissingClaudeIsAClearErrorNotADeadPane(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	t.Setenv("HOME", t.TempDir()) // no claude anywhere
	t.Setenv("PATH", "/nonexistent")
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Project: dir}); err == nil || !strings.Contains(err.Error(), "not installed") {
		t.Fatalf("err = %v", err)
	}
	if newCall(f) != nil {
		t.Fatal("started a tmux session for a missing claude")
	}
}

func TestFirstTmuxServerStartsInItsOwnScope(t *testing.T) { // review I5
	l, f, dir := newLauncher(t, 4000)
	f.noServer = true
	if _, err := l.Launch(tasks.Task{Project: dir, Title: "x", Prompt: "p", Agent: "claude"}); err != nil {
		t.Fatal(err)
	}
	for _, c := range f.calls {
		if len(c) > 1 && c[0] != "tmux" && c[len(c)-len(c)+0] != "" {
			for i, a := range c {
				if a == "new-session" && i > 0 && c[i-1] == "tmux" {
					return
				}
			}
		}
	}
	t.Fatalf("tmux server was not started through systemd-run: %v", f.calls)
}

func TestEveryLaunchCarriesTheCavemanAndPonytailStyle(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	if _, err := l.Launch(tasks.Task{Project: dir, Title: "x", Prompt: "p", Agent: "claude"}); err != nil {
		t.Fatal(err)
	}
	argv := strings.Join(newCall(f), "\x00")
	if !strings.Contains(argv, "--append-system-prompt\x00") || !strings.Contains(argv, "Caveman ultra") || !strings.Contains(argv, "Ponytail ultra") {
		t.Fatalf("argv = %q", argv)
	}
	if i, j := strings.Index(argv, "--append-system-prompt"), strings.LastIndex(argv, "\x00--\x00"); j >= 0 && i > j {
		t.Fatal("the style flag must come before the task prompt")
	}
}

func TestOpenCodeChoosesItsModelThroughItsConfigNotAFlag(t *testing.T) {
	l, f, dir := newLauncher(t, 4000)
	home, _ := os.UserHomeDir()
	_ = home
	os.MkdirAll(filepath.Join(os.Getenv("HOME"), ".opencode", "bin"), 0o755)
	fakeBin(t, os.Getenv("HOME"), ".opencode/bin/opencode")
	if _, err := l.Launch(tasks.Task{Project: dir, Title: "x", Prompt: "hello", Agent: "opencode", Model: "opencode/deepseek-v4.1-flash-free"}); err != nil {
		t.Fatal(err)
	}
	argv := strings.Join(newCall(f), "\x00")
	if !strings.Contains(argv, `"model":"opencode/deepseek-v4.1-flash-free"`) || strings.Contains(argv, "--model") || !strings.Contains(argv, "--standalone") || !strings.Contains(argv, "--prompt\x00hello") {
		t.Fatalf("argv = %q", argv)
	}
	if strings.Contains(argv, "--session-id") || strings.Contains(argv, "append-system-prompt") {
		t.Fatalf("claude-only flags leaked into the opencode command: %q", argv)
	}
}

func TestAgentSessionsGetTheDisplayForClipboardImages(t *testing.T) {
	t.Setenv("XERM_STYLE", "off")
	t.Setenv("DISPLAY", ":0")
	t.Setenv("XAUTHORITY", "/home/u/.Xauthority")
	l, f, dir := newLauncher(t, 4000)
	if _, err := l.Launch(tasks.Task{ID: "t1", Title: "x", Prompt: "p", Project: dir, Agent: "claude", Mode: "plan", MemMB: 1000}); err != nil {
		t.Fatal(err)
	}
	got := strings.Join(newCall(f), " ")
	if !strings.Contains(got, "-e DISPLAY=:0") || !strings.Contains(got, "-e XAUTHORITY=/home/u/.Xauthority") {
		t.Fatalf("display not passed: %s", got)
	}
}
