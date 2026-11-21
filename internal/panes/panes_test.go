package panes

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"xerm/internal/session"
)

type fakeTmux struct {
	out string
	err error
}

func (f fakeTmux) Output(name string, args ...string) ([]byte, error) { return []byte(f.out), f.err }

type fakeProc struct{ root string }

func newProc(t *testing.T) *fakeProc { return &fakeProc{root: t.TempDir()} }

// add creates /proc/<pid> with comm, cmdline, cwd symlink and the child list.
func (f *fakeProc) add(t *testing.T, pid int, comm, cwd string, children []int, cmdline ...string) {
	t.Helper()
	d := filepath.Join(f.root, fmt.Sprint(pid))
	os.MkdirAll(filepath.Join(d, "task", fmt.Sprint(pid)), 0o755)
	os.WriteFile(filepath.Join(d, "comm"), []byte(comm+"\n"), 0o644)
	os.WriteFile(filepath.Join(d, "cmdline"), []byte(strings.Join(cmdline, "\x00")+"\x00"), 0o644)
	var cs []string
	for _, c := range children {
		cs = append(cs, fmt.Sprint(c))
	}
	os.WriteFile(filepath.Join(d, "task", fmt.Sprint(pid), "children"), []byte(strings.Join(cs, " ")), 0o644)
	if cwd != "" {
		os.MkdirAll(cwd, 0o755)
		os.Symlink(cwd, filepath.Join(d, "cwd"))
	}
}

func view(sid, cwd string, first int64) session.View {
	return session.View{SID: sid, CWD: cwd, Agent: "claude", FirstTS: first}
}

func TestResolveByRegistry(t *testing.T) {
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{"panes":[{"tmux":"sub-claude-clipxt-1","cwd":"/p/clipxt","sid":"abc"}]}`), 0o644)
	r := &Resolver{ProcRoot: t.TempDir(), Run: fakeTmux{out: "sub-claude-clipxt-1|%4|900\n"}, RegistryPath: reg}
	got := r.Resolve([]session.View{view("abc", "/p/clipxt", 1)})
	if got["abc"].Tmux != "sub-claude-clipxt-1" || got["abc"].ID != "%4" {
		t.Fatalf("got %+v", got)
	}
}

func TestResolveByProcessTreeResumeArg(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 100, "bash", cwd, []int{101})
	p.add(t, 101, "claude", cwd, nil, "claude", "--resume", "sess-9")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "sub-claude-proj-1|%1|100\n"}}
	got := r.Resolve([]session.View{view("sess-9", cwd, 1), view("other", cwd, 2)})
	if got["sess-9"].Tmux != "sub-claude-proj-1" || got["sess-9"].PID != 101 {
		t.Fatalf("got %+v", got)
	}
	if _, ok := got["other"]; ok {
		t.Fatal("unrelated session must stay unmanaged")
	}
}

func TestResolveByCwdWhenNoResumeArg(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 200, "bash", cwd, []int{201})
	p.add(t, 201, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "sub-claude-proj-1|%2|200\n"}}
	if got := r.Resolve([]session.View{view("s1", cwd, 1)}); got["s1"].Tmux != "sub-claude-proj-1" {
		t.Fatalf("got %+v", got)
	}
}

func TestUnmanagedWhenNoTmux(t *testing.T) {
	r := &Resolver{ProcRoot: t.TempDir(), Run: fakeTmux{err: errors.New("no server running")}}
	if got := r.Resolve([]session.View{view("s1", "/p", 1)}); len(got) != 0 {
		t.Fatalf("got %+v", got)
	}
}

func TestTwoAgentsSameProjectResolveOnlyByExactSessionID(t *testing.T) { // review C3 / Focus 2
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 300, "bash", cwd, []int{301})
	p.add(t, 301, "claude", cwd, nil, "claude")
	p.add(t, 400, "bash", cwd, []int{401})
	p.add(t, 401, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "sub-claude-proj-1|%1|300\nsub-claude-proj-2|%2|400\n"}}
	got := r.Resolve([]session.View{view("older", cwd, 10), view("newer", cwd, 20)})
	if len(got) != 0 {
		t.Fatalf("two unidentified claudes in one project must be read-only, not guessed: %+v", got)
	}
	p.add(t, 401, "claude", cwd, nil, "claude", "--session-id", "newer")
	p.add(t, 301, "claude", cwd, nil, "claude", "--session-id", "older")
	got = r.Resolve([]session.View{view("older", cwd, 10), view("newer", cwd, 20)})
	if got["older"].ID != "%1" || got["newer"].ID != "%2" {
		t.Fatalf("exact ids must map to their own panes: %+v", got)
	}
}

func TestPaneProcessItselfIsClaude(t *testing.T) { // Sublime starts claude directly as the pane command
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 500, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "sub-claude-proj-0|%7|500\n"}}
	if got := r.Resolve([]session.View{view("s1", cwd, 1)}); got["s1"].ID != "%7" {
		t.Fatalf("got %+v", got)
	}
}

func TestEndedSessionDoesNotStealALivePane(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 600, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "s|%1|600\n"}}
	old, live := view("old", cwd, 1), view("live", cwd, 50)
	old.LastTS, live.LastTS = 10, 99
	if got := r.Resolve([]session.View{old, live}); got["live"].ID != "%1" || got["old"].ID != "" {
		t.Fatalf("newest session must take the single live process: %+v", got)
	}
}

func TestRegistryIgnoredWhenTmuxSessionGone(t *testing.T) {
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{"panes":[{"tmux":"gone","sid":"abc"}]}`), 0o644)
	r := &Resolver{ProcRoot: t.TempDir(), Run: fakeTmux{out: "other|%1|1\n"}, RegistryPath: reg}
	if got := r.Resolve([]session.View{view("abc", "/p", 1)}); len(got) != 0 {
		t.Fatalf("got %+v", got)
	}
}

func TestTargetNeverPrefixMatches(t *testing.T) {
	if (Pane{Tmux: "sub-claude-p-1"}).Target() != "=sub-claude-p-1" || (Pane{ID: "%3"}).Target() != "%3" {
		t.Fatal("target must be the pane id, or an exact session match")
	}
}

func TestCorruptRegistryIsIgnored(t *testing.T) {
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{broken`), 0o644)
	r := &Resolver{ProcRoot: t.TempDir(), Run: fakeTmux{err: errors.New("x")}, RegistryPath: reg}
	if got := r.Resolve([]session.View{view("s", "/p", 1)}); len(got) != 0 {
		t.Fatalf("got %+v", got)
	}
}

func TestNewHonoursXermData(t *testing.T) {
	t.Setenv("XERM_DATA", "/tmp/xd")
	if r := New(); r.RegistryPath != "/tmp/xd/panes.json" {
		t.Fatalf("registry = %s", r.RegistryPath)
	}
}

func TestSessionFileGivesExactIDForTwoAgentsInOneProject(t *testing.T) { // Claude Code writes ~/.claude/sessions/<pid>.json
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 301, "claude", cwd, nil, "claude")
	p.add(t, 401, "claude", cwd, nil, "claude")
	sd := t.TempDir()
	os.WriteFile(filepath.Join(sd, "301.json"), []byte(`{"pid":301,"sessionId":"older","cwd":"`+cwd+`"}`), 0o600)
	os.WriteFile(filepath.Join(sd, "401.json"), []byte(`{"pid":401,"sessionId":"newer","cwd":"`+cwd+`"}`), 0o600)
	r := &Resolver{ProcRoot: p.root, SessionsDir: sd, Run: fakeTmux{out: "a|%1|301\nb|%2|401\n"}}
	got := r.Resolve([]session.View{view("older", cwd, 10), view("newer", cwd, 20)})
	if got["older"].ID != "%1" || got["newer"].ID != "%2" {
		t.Fatalf("got %+v", got)
	}
}

func TestResumedSessionIsFoundByItsNewIDNotTheOneItWasResumedFrom(t *testing.T) { // claude --resume OLD forks into NEW
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 301, "claude", cwd, nil, "claude", "--resume", "old-id")
	sd := t.TempDir()
	os.WriteFile(filepath.Join(sd, "301.json"), []byte(`{"pid":301,"sessionId":"new-id","cwd":"`+cwd+`"}`), 0o600)
	r := &Resolver{ProcRoot: p.root, SessionsDir: sd, Run: fakeTmux{out: "a|%1|301\n"}}
	got := r.Resolve([]session.View{view("old-id", cwd, 500), view("new-id", cwd, 5)})
	if got["new-id"].ID != "%1" {
		t.Fatalf("the live session got no pane (it would show as read-only): %+v", got)
	}
	if _, dup := got["old-id"]; dup {
		t.Fatalf("the old session must not also claim the pane: %+v", got)
	}
}

func TestSessionFileForAnotherPIDIsIgnored(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 301, "claude", cwd, nil, "claude")
	p.add(t, 401, "claude", cwd, nil, "claude")
	sd := t.TempDir()
	os.WriteFile(filepath.Join(sd, "301.json"), []byte(`{"pid":999,"sessionId":"x"}`), 0o600) // pid mismatch: stale or forged
	r := &Resolver{ProcRoot: p.root, SessionsDir: sd, Run: fakeTmux{out: "a|%1|301\nb|%2|401\n"}}
	if got := r.Resolve([]session.View{view("x", cwd, 1)}); len(got) != 0 {
		t.Fatalf("got %+v", got)
	}
}

func TestOrphansAreClaudePanesNoSessionAccountsFor(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	other := filepath.Join(t.TempDir(), "other")
	p.add(t, 100, "claude", cwd, nil, "claude")                            // pane process is claude, no id anywhere: orphan
	p.add(t, 200, "claude", other, nil, "claude", "--resume", "known-sid") // matched to a view
	p.add(t, 300, "bash", other, nil, "bash")                              // not claude
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "a|%0|100\nb|%1|200\nc|%2|300\n"}}
	kv := view("known-sid", other, 1)
	kv.Live = true
	got := r.Orphans([]session.View{kv})
	if len(got) != 1 || got[0].PaneID != "%0" || got[0].PID != 100 || got[0].CWD != cwd {
		t.Fatalf("orphans = %+v", got)
	}
}

func TestACwdMatchedProcessIsNotAnOrphan(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 100, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "a|%0|100\n"}}
	lv := view("s1", cwd, 1)
	lv.Live = true
	if got := r.Orphans([]session.View{lv}); len(got) != 0 {
		t.Fatalf("orphans = %+v", got)
	}
}

func TestAnEndedSessionInTheSameFolderDoesNotHideALivePane(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 100, "claude", cwd, nil, "claude")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "a|%0|100\n"}}
	if got := r.Orphans([]session.View{view("old", cwd, 1)}); len(got) != 1 {
		t.Fatalf("orphans = %+v", got)
	}
}

func TestOpenCodeClientIsAPaneProcessButItsServerIsNot(t *testing.T) {
	p := newProc(t)
	cwd := filepath.Join(t.TempDir(), "proj")
	p.add(t, 100, "opencode", cwd, nil, "/home/u/.opencode/bin/opencode", "--model", "opencode/x")
	p.add(t, 200, "opencode", cwd, nil, "/home/u/.opencode/bin/opencode", "serve", "--service")
	r := &Resolver{ProcRoot: p.root, Run: fakeTmux{out: "a|%0|100\nb|%1|200\n"}}
	oc := view("ses_1", cwd, 1)
	oc.Agent, oc.Live = "opencode", true
	cl := view("claude-sid", cwd, 2) // a newer Claude session in the same folder must not steal the pane
	cl.Live = true
	got := r.Resolve([]session.View{oc, cl})
	if got["ses_1"].ID != "%0" || got["claude-sid"].ID != "" {
		t.Fatalf("got %+v", got)
	}
	if o := r.Orphans([]session.View{cl}); len(o) != 1 || o[0].Kind != "opencode" || o[0].PaneID != "%0" {
		t.Fatalf("orphans = %+v", o)
	}
}
