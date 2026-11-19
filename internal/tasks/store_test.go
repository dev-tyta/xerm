package tasks

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func tmpStore(t *testing.T) (*Store, string) {
	t.Helper()
	p := filepath.Join(t.TempDir(), "tasks.jsonl")
	return &Store{Path: p, Now: func() time.Time { return time.Unix(1_000_000, 0) }}, p
}

func TestAddAndRoundTrip(t *testing.T) {
	s, _ := tmpStore(t)
	a, err := s.Add(Task{Title: "Fix bug", Prompt: "fix it", Project: "/p", DoneWhen: "tests pass"})
	if err != nil || a.ID == "" || a.State != Draft {
		t.Fatalf("a=%+v err=%v", a, err)
	}
	b, _ := s.Add(Task{Title: "Second", Prompt: "x", Project: "/p"})
	if a.ID == b.ID {
		t.Fatal("ids must be unique")
	}
	if _, err := s.SetState(a.ID, Queued); err != nil {
		t.Fatal(err)
	}
	s2 := &Store{Path: s.Path}
	got, ro, err := s2.Load()
	if err != nil || ro || len(got) != 2 {
		t.Fatalf("got=%v ro=%v err=%v", got, ro, err)
	}
	for _, x := range got {
		if x.ID == a.ID && (x.State != Queued || x.DoneWhen != "tests pass") {
			t.Fatalf("a = %+v", x)
		}
	}
}

func TestLoadSkipsCorruptLines(t *testing.T) { // Review Focus 5
	s, p := tmpStore(t)
	s.Add(Task{Title: "ok", Prompt: "p", Project: "/p"})
	f, _ := os.OpenFile(p, os.O_APPEND|os.O_WRONLY, 0o600)
	f.WriteString("{not json\n{\"v\":1,\"op\":\"put\",\"task\":{\"id\":\"t9\",\"title\":\"half")
	f.Close()
	got, _, err := (&Store{Path: p}).Load()
	if err != nil || len(got) != 1 || got[0].Title != "ok" {
		t.Fatalf("got=%v err=%v", got, err)
	}
	if _, err := s.Add(Task{Title: "after", Prompt: "p", Project: "/p"}); err != nil {
		t.Fatal(err)
	}
	got, _, _ = (&Store{Path: p}).Load()
	if len(got) != 2 {
		t.Fatalf("append after a torn line lost data: %v", got)
	}
}

func TestFutureVersionLoadsReadOnly(t *testing.T) { // Review Focus 5
	p := filepath.Join(t.TempDir(), "tasks.jsonl")
	os.WriteFile(p, []byte(`{"v":1,"op":"put","task":{"id":"t1","title":"old","state":"draft"}}`+"\n"+
		`{"v":2,"op":"put","task":{"id":"t2","title":"new","state":"draft","shiny":true}}`+"\n"), 0o600)
	s := &Store{Path: p}
	got, ro, err := s.Load()
	if err != nil || !ro || len(got) != 1 {
		t.Fatalf("got=%v ro=%v err=%v", got, ro, err)
	}
	before, _ := os.ReadFile(p)
	if _, err := s.Add(Task{Title: "x", Prompt: "p", Project: "/p"}); err == nil {
		t.Fatal("must refuse to write a file with a newer schema")
	}
	after, _ := os.ReadFile(p)
	if string(before) != string(after) {
		t.Fatal("file modified")
	}
}

func TestValidation(t *testing.T) {
	s, _ := tmpStore(t)
	for _, bad := range []Task{{Prompt: "p", Project: "/p"}, {Title: "t", Project: "/p"}, {Title: "t", Prompt: "p"}, {Title: strings.Repeat("x", 300), Prompt: "p", Project: "/p"}} {
		if _, err := s.Add(bad); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
}

func TestStateTransitionsAreChecked(t *testing.T) {
	s, _ := tmpStore(t)
	a, _ := s.Add(Task{Title: "t", Prompt: "p", Project: "/p"})
	if _, err := s.SetState(a.ID, Running); err == nil {
		t.Fatal("draft must not jump to running without approval")
	}
	if _, err := s.SetState("nope", Queued); err == nil {
		t.Fatal("unknown id must error")
	}
	s.SetState(a.ID, Queued)
	s.SetState(a.ID, Cancelled)
	if _, err := s.SetState(a.ID, Queued); err == nil {
		t.Fatal("cancelled is final")
	}
}

func TestValidateRejectsUnlaunchableTasks(t *testing.T) { // review I8
	s, _ := tmpStore(t)
	for _, bad := range []Task{
		{Title: "t", Prompt: "p", Project: "/p", Agent: "evil; x"},
		{Title: "t", Prompt: "p", Project: "/p", Mode: "bypassPermissions"},
		{Title: "t", Prompt: strings.Repeat("x", 70_000), Project: "/p"},
	} {
		if _, err := s.Add(bad); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
	if _, err := s.Add(Task{Title: "t", Prompt: "p", Project: "/p", Agent: "claude", Mode: "plan"}); err != nil {
		t.Fatal(err)
	}
}

func TestEditingAQueuedTaskRequiresApprovalAgain(t *testing.T) { // review minor
	s, _ := tmpStore(t)
	a, _ := s.Add(Task{Title: "t", Prompt: "p", Project: "/p"})
	s.SetState(a.ID, Queued)
	a.Prompt = "changed"
	got, err := s.Update(a)
	if err != nil || got.State != Draft {
		t.Fatalf("got=%+v err=%v", got, err)
	}
}

func TestCompactKeepsLatestPerTaskAndDropsOldFinished(t *testing.T) {
	s, p := tmpStore(t)
	a, _ := s.Add(Task{Title: "keep", Prompt: "p", Project: "/p"})
	s.SetState(a.ID, Queued)
	old, _ := s.Add(Task{Title: "old", Prompt: "p", Project: "/p"})
	s.SetState(old.ID, Cancelled)
	later := &Store{Path: p, Now: func() time.Time { return time.Unix(1_000_000+40*86400, 0) }}
	if err := later.Compact(time.Unix(1_000_000+40*86400, 0), 30); err != nil {
		t.Fatal(err)
	}
	got, _, _ := (&Store{Path: p}).Load()
	if len(got) != 1 || got[0].Title != "keep" || got[0].State != Queued {
		t.Fatalf("got = %+v", got)
	}
	if b, _ := os.ReadFile(p); strings.Count(string(b), "\n") != 1 {
		t.Fatalf("file = %q", b)
	}
	os.WriteFile(p, []byte(`{"v":2,"op":"put","task":{"id":"x","title":"new"}}`+"\n"), 0o600)
	before, _ := os.ReadFile(p)
	later.Compact(time.Now(), 30)
	if after, _ := os.ReadFile(p); string(before) != string(after) {
		t.Fatal("compacted a read-only (newer schema) file")
	}
}
