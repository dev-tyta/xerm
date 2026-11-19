package main

import (
	"strings"
	"testing"
	"time"

	"xerm/internal/accounts"
)

var now0 = time.Date(2026, 11, 19, 9, 30, 15, 0, time.UTC)

func env(m map[string]string) func(string) string { return func(k string) string { return m[k] } }

func TestPlanRunsInTmuxWithActiveAccountEnv(t *testing.T) {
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
