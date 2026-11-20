package daemon

import (
	"strings"
	"testing"

	"xerm/internal/memory"
	"xerm/internal/session"
)

func TestFinishedSessionsLeaveADigestAndAgentsNotesAreShared(t *testing.T) {
	d, _, _ := accountDaemon(t)
	d.Memory = &memory.Store{Dir: t.TempDir()}
	v := session.View{SID: "11111111-2222-4333-8444-555555555555", Agent: "claude", CWD: "/work/app", Status: session.Working, Prompt: "add login", Files: []string{"a.go", "b.go"}}
	d.digestTick([]session.View{v})
	v.Status, v.Text = session.Done, "Login added, tests pass."
	d.digestTick([]session.View{v})
	d.digestTick([]session.View{v}) // still done: not written again
	raw, err := call(t, d, "memory.recall", map[string]any{"project": "/work/app"})
	if err != nil || !strings.Contains(string(raw), "Asked: add login | Result: Login added, tests pass. | Files (2): a.go, b.go") {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
	if strings.Count(string(raw), "digest:") > 0 && strings.Count(string(raw), `"kind":"session"`) != 1 {
		t.Fatalf("digest written more than once: %s", raw)
	}
	if _, err := call(t, d, "memory.add", map[string]any{"agent": "opencode", "project": "/work/app", "kind": "warning", "text": "migrations are not reversible", "key": "digest:x"}); err != nil {
		t.Fatal(err)
	}
	raw, _ = call(t, d, "memory.recall", map[string]any{"project": "/work/app", "text": "migrations"})
	if !strings.Contains(string(raw), "migrations are not reversible") || strings.Contains(string(raw), "digest:x") {
		t.Fatalf("raw=%s", raw)
	}
}

func TestADigestIsNotWrittenForTheFirstSightingOrForOtherTools(t *testing.T) {
	d, _, _ := accountDaemon(t)
	d.Memory = &memory.Store{Dir: t.TempDir()}
	d.digestTick([]session.View{{SID: "s1", Agent: "claude", CWD: "/p", Status: session.Done}}) // first sight: nothing happened yet
	d.digestTick([]session.View{{SID: "g1", Agent: "gemini", CWD: "/p", Status: session.Working}})
	d.digestTick([]session.View{{SID: "g1", Agent: "gemini", CWD: "/p", Status: session.Done}})
	if n := d.Memory.Recall(memory.Query{Project: "/p"}); len(n) != 0 {
		t.Fatalf("notes = %+v", n)
	}
}
