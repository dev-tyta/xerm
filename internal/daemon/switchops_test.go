package daemon

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"xerm/internal/session"
	"xerm/internal/tasks"
)

func gitRepo(t *testing.T) string {
	dir := t.TempDir()
	for _, c := range [][]string{{"init", "-q"}, {"config", "user.email", "a@b.c"}, {"config", "user.name", "t"}} {
		exec.Command("git", append([]string{"-C", dir}, c...)...).Run()
	}
	os.WriteFile(filepath.Join(dir, "a.go"), []byte("package a\n"), 0o644)
	exec.Command("git", "-C", dir, "add", ".").Run()
	exec.Command("git", "-C", dir, "commit", "-qm", "init").Run()
	os.WriteFile(filepath.Join(dir, "a.go"), []byte("package a\n// claude's unfinished edit\n"), 0o644) // dirty at hand-over
	return dir
}

func switchDaemon(t *testing.T) (*Daemon, *fakeStarter, string) {
	d, fs := taskDaemon(t, tasks.Policy{Mode: "ask"})
	dir := gitRepo(t)
	d.ReapPath = filepath.Join(t.TempDir(), "reap.json")
	d.reply.Sessions = []session.View{{SID: "11111111-2222-4333-8444-555555555555", Agent: "claude", Project: "proj", CWD: dir, Status: session.Done,
		Prompt: "add feature x", Text: "Half done: the parser is written, tests missing.",
		Tasks: []session.Task{{Subject: "parser", Status: "completed"}, {Subject: "tests", Status: "pending"}}}}
	return d, fs, dir
}

func TestHandingOverStartsOpenCodeWithAFreeModelAndTheHandoff(t *testing.T) {
	d, fs, dir := switchDaemon(t)
	if _, err := call(t, d, "agent.switch", map[string]string{"sid": "11111111-2222-4333-8444-555555555555"}); err != nil {
		t.Fatal(err)
	}
	if len(fs.launched) != 1 {
		t.Fatalf("launched %d", len(fs.launched))
	}
	g := fs.launched[0]
	if g.Agent != "opencode" || g.Model != "opencode/deepseek-v4.1-flash-free" || g.Project != dir {
		t.Fatalf("launch = %+v", g)
	}
	for _, want := range []string{"usage limit ran out", "add feature x", "parser", "tests"} {
		if !strings.Contains(g.Prompt, want) {
			t.Errorf("brief lacks %q:\n%s", want, g.Prompt)
		}
	}
	if _, err := os.Stat(filepath.Join(d.switchDir(), "11111111-2222-4333-8444-555555555555.json")); err != nil {
		t.Fatal("no hand-over record")
	}
}

func TestReturningResumesClaudeAndShowsOnlyWhatTheFreeModelChanged(t *testing.T) {
	d, fs, dir := switchDaemon(t)
	sid := "11111111-2222-4333-8444-555555555555"
	call(t, d, "agent.switch", map[string]string{"sid": sid})
	os.WriteFile(filepath.Join(dir, "a.go"), []byte("package a\n// claude's unfinished edit\nfunc F() int { return 2 }\n"), 0o644) // the free model's work
	os.WriteFile(filepath.Join(dir, "new.go"), []byte("package a\n"), 0o644)
	if _, err := call(t, d, "agent.return", map[string]string{"sid": sid}); err != nil {
		t.Fatal(err)
	}
	g := fs.launched[1]
	if g.Agent == "opencode" || g.Resume != sid || g.Project != dir {
		t.Fatalf("return launch = %+v", g)
	}
	if !strings.Contains(g.Prompt, "free model") || !strings.Contains(g.Prompt, "func F() int") || !strings.Contains(g.Prompt, "new.go") {
		t.Fatalf("review brief:\n%s", g.Prompt)
	}
	if strings.Contains(g.Prompt, "+// claude's unfinished edit") {
		t.Fatalf("Claude's own earlier edit was shown as the free model's work:\n%s", g.Prompt)
	}
	if _, err := call(t, d, "agent.return", map[string]string{"sid": sid}); err == nil {
		t.Fatal("a second return of the same hand-over was accepted")
	}
}

func TestReturnWithNoChangesSaysSo(t *testing.T) {
	d, fs, _ := switchDaemon(t)
	sid := "11111111-2222-4333-8444-555555555555"
	call(t, d, "agent.switch", map[string]string{"sid": sid})
	call(t, d, "agent.return", map[string]string{"sid": sid})
	if !strings.Contains(fs.launched[1].Prompt, "No file changes were made") {
		t.Fatalf("prompt:\n%s", fs.launched[1].Prompt)
	}
}

func TestSwitchRefusesUnknownOrBadInput(t *testing.T) {
	d, _, _ := switchDaemon(t)
	for _, a := range []map[string]string{{"sid": "nope"}, {"sid": "99999999-2222-4333-8444-555555555555"}, {"sid": "11111111-2222-4333-8444-555555555555", "model": "x; rm -rf /"}} {
		if _, err := call(t, d, "agent.switch", a); err == nil {
			t.Fatalf("accepted %v", a)
		}
	}
	if _, err := call(t, d, "agent.return", map[string]string{"sid": "../../etc"}); err == nil {
		t.Fatal("accepted a traversing sid")
	}
}
