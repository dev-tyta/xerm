package main

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/accounts"
)

var now0 = time.Date(2026, 11, 19, 9, 30, 15, 0, time.UTC)

func env(m map[string]string) func(string) string { return func(k string) string { return m[k] } }

func TestPlanRunsInTmuxWithActiveAccountEnv(t *testing.T) {
	t.Setenv("XERM_STYLE", "off") // exact argv without the style prompt
	acct := accounts.Account{ID: "work", Name: "Work", Dir: "/home/u/.claude-work"}
	p := planClaude([]string{"--resume", "abc"}, "/home/u/My Proj", env(nil), acct, true, true, now0)
	if p.Mode != "tmux" || p.Session != "sub-claude-My_Proj-093015" {
		t.Fatalf("plan = %+v", p)
	}
	joined := strings.Join(p.Env, " ")
	if !strings.Contains(joined, "CLAUDE_CONFIG_DIR=/home/u/.claude-work") || !strings.Contains(joined, "XERM_ACCOUNT=Work") {
		t.Fatalf("env = %v", p.Env)
	}
	if strings.Join(p.Args, " ") != "--resume abc" {
		t.Fatalf("args = %v", p.Args)
	}
}

func TestDefaultAccountSetsNoConfigDir(t *testing.T) {
	p := planClaude(nil, "/p", env(nil), accounts.Account{ID: "default", Name: "Default", Dir: "/home/u/.claude"}, true, true, now0)
	for _, e := range p.Env {
		if strings.HasPrefix(e, "CLAUDE_CONFIG_DIR=") {
			t.Fatalf("default account must use Claude's own default: %v", p.Env)
		}
	}
	if !strings.Contains(strings.Join(p.Env, " "), "XERM_ACCOUNT=Default") {
		t.Fatalf("env = %v", p.Env)
	}
}

func TestDirectWhenAlreadyInTmuxNotATTYOrOptedOut(t *testing.T) {
	d := accounts.Account{ID: "default", Name: "Default"}
	for name, p := range map[string]plan{
		"in tmux":   planClaude(nil, "/p", env(map[string]string{"TMUX": "/tmp/x"}), d, true, true, now0),
		"no tty":    planClaude(nil, "/p", env(nil), d, false, true, now0),
		"opted out": planClaude(nil, "/p", env(map[string]string{"XERM_NO_TMUX": "1"}), d, true, true, now0),
		"no tmux":   planClaude(nil, "/p", env(nil), d, true, false, now0),
	} {
		if p.Mode != "direct" {
			t.Errorf("%s: mode = %s", name, p.Mode)
		}
	}
}

func TestNonInteractiveCommandsRunDirectly(t *testing.T) {
	d := accounts.Account{ID: "default", Name: "Default"}
	for _, args := range [][]string{{"-p", "hi"}, {"--print", "x"}, {"--version"}, {"mcp", "list"}, {"update"}, {"--help"}, {"doctor"}} {
		if p := planClaude(args, "/p", env(nil), d, true, true, now0); p.Mode != "direct" {
			t.Errorf("%v ran in tmux", args)
		}
	}
}

func TestShellInitBlockIsIdempotent(t *testing.T) {
	block := shellBlock()
	rc := "export A=1\n"
	once := addBlock(rc, block)
	twice := addBlock(once, block)
	if once != twice || strings.Count(twice, "xerm shell integration") != 2 { // begin + end markers
		t.Fatalf("not idempotent: %q", twice)
	}
	if removeBlock(twice) != rc {
		t.Fatalf("remove did not restore: %q", removeBlock(twice))
	}
}

func TestMergeEnvReplacesInheritedValuesInsteadOfDuplicatingThem(t *testing.T) { // review I3
	base := []string{"A=1", "CLAUDE_CONFIG_DIR=/old", "B=2"}
	got := mergeEnv(base, []string{"CLAUDE_CONFIG_DIR=/new", "X=9"}, nil)
	n := 0
	for _, e := range got {
		if strings.HasPrefix(e, "CLAUDE_CONFIG_DIR=") {
			n++
			if e != "CLAUDE_CONFIG_DIR=/new" {
				t.Fatalf("kept the inherited value: %v", got)
			}
		}
	}
	if n != 1 || !contains(got, "A=1") || !contains(got, "X=9") {
		t.Fatalf("env = %v", got)
	}
	if got := mergeEnv(base, nil, []string{"CLAUDE_CONFIG_DIR"}); contains(got, "CLAUDE_CONFIG_DIR=/old") {
		t.Fatalf("the default account must clear an inherited account folder: %v", got)
	}
}

func contains(s []string, v string) bool {
	for _, x := range s {
		if x == v {
			return true
		}
	}
	return false
}

func TestSessionEnvKeepsTheCallersEnvironmentAndAppliesTheAccount(t *testing.T) { // review I4
	environ := []string{"PATH=/venv/bin:/usr/bin", "VIRTUAL_ENV=/venv", "ANTHROPIC_API_KEY=k", "CLAUDE_CODE_USE_BEDROCK=1",
		"TMUX=/tmp/tmux-1/default,1,0", "TMUX_PANE=%3", "CLAUDE_CONFIG_DIR=/old"}
	acct := accounts.Account{ID: "work", Name: "Work", Dir: "/home/u/.claude-work"}
	p := planClaude([]string{"--resume", "abc"}, "/p", env(nil), acct, true, true, now0)
	got := strings.Join(sessionEnv(p, environ), "\n")
	for _, want := range []string{"VIRTUAL_ENV=/venv", "ANTHROPIC_API_KEY=k", "CLAUDE_CODE_USE_BEDROCK=1", "PATH=/venv/bin:/usr/bin",
		"CLAUDE_CONFIG_DIR=/home/u/.claude-work", "XERM_ACCOUNT=Work", "SUBLIME_AGENT=claude"} {
		if !strings.Contains(got, want) {
			t.Errorf("missing %q in %s", want, got)
		}
	}
	for _, bad := range []string{"TMUX=", "TMUX_PANE=", "CLAUDE_CONFIG_DIR=/old"} {
		if strings.Contains(got, bad) {
			t.Errorf("must not pass %q: %s", bad, got)
		}
	}
}

func TestDefaultAccountDropsTheInheritedAccountFolder(t *testing.T) {
	p := planClaude(nil, "/p", env(nil), accounts.Account{ID: "default", Name: "Default", Dir: "/home/u/.claude"}, true, true, now0)
	if got := strings.Join(sessionEnv(p, []string{"CLAUDE_CONFIG_DIR=/old", "A=1"}), "\n"); strings.Contains(got, "CLAUDE_CONFIG_DIR") || !strings.Contains(got, "A=1") {
		t.Fatalf("env = %s", got)
	}
}

func TestSecretsNeverAppearOnTheTmuxCommandLine(t *testing.T) { // review minor
	p := planClaude([]string{"--resume", "abc"}, "/p", env(nil), accounts.Account{ID: "default", Name: "Default"}, true, true, now0)
	dir := t.TempDir()
	file, err := writeEnvFile(dir, sessionEnv(p, []string{"ANTHROPIC_API_KEY=sk-SECRET", "A=1"}))
	if err != nil {
		t.Fatal(err)
	}
	if fi, _ := os.Stat(file); fi.Mode().Perm() != 0o600 {
		t.Fatalf("env file mode = %v", fi.Mode())
	}
	a := tmuxArgs(p, "/p", "/usr/bin/xerm", "/usr/bin/claude", file)
	if joined := strings.Join(a, " "); strings.Contains(joined, "SECRET") || !strings.Contains(joined, "exec-env "+file+" /usr/bin/claude") {
		t.Fatalf("args = %v", a)
	}
	if b, _ := os.ReadFile(file); !strings.Contains(string(b), "ANTHROPIC_API_KEY=sk-SECRET\x00") {
		t.Fatalf("env file = %q", b)
	}
}

func TestExecEnvDeletesTheFileAndRefusesOtherFiles(t *testing.T) {
	var out, errw bytes.Buffer
	if code := execEnvCmd([]string{"/etc/passwd", "/bin/true"}, &out, &errw); code != 2 {
		t.Fatalf("code=%d", code)
	}
	file, _ := writeEnvFile(t.TempDir(), []string{"A=1"})
	b, _ := os.ReadFile(file)
	if !strings.Contains(string(b), "A=1") {
		t.Fatal("setup")
	}
	if code := execEnvCmd([]string{file + "-missing", "/bin/true"}, &out, &errw); code != 2 && code != 1 {
		t.Fatalf("code=%d", code)
	}
}

func TestRcFilesAreWrittenAtomicallyThroughSymlinksKeepingTheFirstBackup(t *testing.T) { // review minor
	dir := t.TempDir()
	real := filepath.Join(dir, "dotfiles", "bashrc")
	os.MkdirAll(filepath.Dir(real), 0o755)
	os.WriteFile(real, []byte("alias x=y\n"), 0o600)
	link := filepath.Join(dir, ".bashrc")
	os.Symlink(real, link)
	if err := writeFileAtomic(link, []byte("new\n")); err != nil {
		t.Fatal(err)
	}
	if fi, _ := os.Lstat(link); fi.Mode()&os.ModeSymlink == 0 {
		t.Fatal("the symlink was replaced by a regular file")
	}
	if b, _ := os.ReadFile(real); string(b) != "new\n" {
		t.Fatalf("real file = %q", b)
	}
	if fi, _ := os.Stat(real); fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode())
	}
	if m, _ := filepath.Glob(filepath.Join(dir, "dotfiles", ".xerm-tmp-*")); len(m) != 0 {
		t.Fatalf("temp files left: %v", m)
	}
}

func TestSessionNameCollisionGetsASuffix(t *testing.T) {
	taken := map[string]bool{"sub-claude-p-093015": true, "sub-claude-p-093015-2": true}
	if got := uniqueSession("sub-claude-p-093015", func(n string) bool { return taken[n] }); got != "sub-claude-p-093015-3" {
		t.Fatalf("got %q", got)
	}
}

func TestShellBlockFallsBackToPlainClaudeWhenXermIsGone(t *testing.T) { // review I11 + minor
	b := shellBlock()
	if !strings.Contains(b, "function claude") || !strings.Contains(b, "command -v xerm") || !strings.Contains(b, "command claude") {
		t.Fatalf("block = %s", b)
	}
	if strings.Contains(b, "claude()") {
		t.Fatal("the name() form breaks when the user already has an alias named claude")
	}
}

func TestEveryXermClaudeSessionCarriesTheStyleExceptSubcommands(t *testing.T) {
	acct := accounts.Account{ID: "default", Name: "Default", Dir: "/home/u/.claude"}
	p := planClaude(nil, "/p", env(nil), acct, true, true, now0)
	if len(p.Args) != 2 || p.Args[0] != "--append-system-prompt" || !strings.Contains(p.Args[1], "Ponytail ultra") {
		t.Fatalf("args = %v", p.Args)
	}
	if p := planClaude([]string{"mcp", "list"}, "/p", env(nil), acct, true, true, now0); len(p.Args) != 2 {
		t.Fatalf("subcommand got the style: %v", p.Args)
	}
}

func TestExecEnvKeepsTmuxsOwnVariablesButNotTheRestOfTheLiveEnvironment(t *testing.T) { // review
	t.Setenv("TMUX", "/tmp/tmux-1/default,1,0")
	t.Setenv("TMUX_PANE", "%9")
	t.Setenv("TERM", "tmux-256color")
	t.Setenv("CLAUDE_CONFIG_DIR", "/old") // must NOT come back
	got := strings.Join(envFromFile([]byte("A=1\x00TERM=xterm\x00")), "\n")
	for _, want := range []string{"A=1", "TMUX=/tmp/tmux-1/default,1,0", "TMUX_PANE=%9", "TERM=tmux-256color"} {
		if !strings.Contains(got, want) {
			t.Errorf("missing %q in %s", want, got)
		}
	}
	if strings.Contains(got, "CLAUDE_CONFIG_DIR") || strings.Contains(got, "TERM=xterm") {
		t.Fatalf("env = %s", got)
	}
}
