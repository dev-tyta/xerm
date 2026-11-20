package memory

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func newStore(t *testing.T) *Store {
	clock := time.Unix(1_800_000_000, 0)
	return &Store{Dir: t.TempDir(), Now: func() time.Time { clock = clock.Add(time.Second); return clock }}
}

func TestAnAgentsNoteIsReadBackByAnotherAgentInTheSameProject(t *testing.T) {
	s := newStore(t)
	if _, err := s.Add(Note{Agent: "claude", SID: "s1", Project: "/p/app", Kind: "decision", Text: "Use sqlite, not postgres, for the cache.", Tags: []string{"DB"}}); err != nil {
		t.Fatal(err)
	}
	s.Add(Note{Agent: "opencode", SID: "s2", Project: "/p/other", Kind: "fact", Text: "other project fact"})
	s.Add(Note{Agent: "opencode", Project: "", Kind: "warning", Text: "never commit .env files"})
	got := s.Recall(Query{Project: "/p/app"})
	if len(got) != 2 || got[0].Text != "never commit .env files" || got[1].Agent != "claude" || got[1].Tags[0] != "db" {
		t.Fatalf("got %+v", got)
	}
	if hits := s.Recall(Query{Project: "/p/app", Text: "SQLITE cache"}); len(hits) != 1 || hits[0].Kind != "decision" {
		t.Fatalf("search = %+v", hits)
	}
	if hits := s.Recall(Query{Project: "/p/app", Kinds: []string{"warning"}}); len(hits) != 1 {
		t.Fatalf("kind filter = %+v", hits)
	}
}

func TestANoteWithTheSameKeyReplacesTheOldOne(t *testing.T) {
	s := newStore(t)
	s.Add(Note{Agent: "claude", Project: "/p", Kind: "session", Key: "digest:s1", Text: "first digest"})
	s.Add(Note{Agent: "claude", Project: "/p", Kind: "session", Key: "digest:s1", Text: "second digest"})
	got := s.Recall(Query{Project: "/p"})
	if len(got) != 1 || got[0].Text != "second digest" {
		t.Fatalf("got %+v", got)
	}
}

func TestBadNotesAreRefused(t *testing.T) {
	s := newStore(t)
	for _, n := range []Note{{Agent: "a", Project: "/p", Kind: "decision"}, {Agent: "a", Project: "/p", Kind: "nonsense", Text: "x"},
		{Project: "/p", Kind: "fact", Text: "x"}, {Agent: "a", Project: "relative", Kind: "fact", Text: "x"}} {
		if _, err := s.Add(n); err == nil {
			t.Fatalf("accepted %+v", n)
		}
	}
	n, _ := s.Add(Note{Agent: "a", Project: "/p", Kind: "fact", Text: strings.Repeat("é", 5000)})
	if len([]rune(n.Text)) != maxText {
		t.Fatalf("text length %d", len([]rune(n.Text)))
	}
}

func TestFilesAreSeparatePerProjectAndPrivate(t *testing.T) {
	s := newStore(t)
	s.Add(Note{Agent: "a", Project: "/p1", Kind: "fact", Text: "one"})
	s.Add(Note{Agent: "a", Project: "/p2", Kind: "fact", Text: "two"})
	files, _ := filepath.Glob(filepath.Join(s.Dir, "*.jsonl"))
	if len(files) != 2 {
		t.Fatalf("files = %v", files)
	}
	if fi, _ := os.Stat(files[0]); fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode())
	}
}

func TestFleetFilterAndCompaction(t *testing.T) {
	s := newStore(t)
	for i := 0; i < 1500; i++ {
		f := ""
		if i%2 == 0 {
			f = "team-a"
		}
		s.Add(Note{Agent: "a", Project: "/p", Kind: "fact", Fleet: f, Text: fmt.Sprintf("note %d %s", i, strings.Repeat("x", 300))})
	}
	if got := s.Recall(Query{Project: "/p", Fleet: "team-a", Limit: 50}); len(got) != 50 || got[0].Fleet != "team-a" {
		t.Fatalf("fleet = %d", len(got))
	}
	s.Compact()
	if n := len(s.loadPath(s.file("/p"))); n != keepLast {
		t.Fatalf("after compaction %d notes", n)
	}
	if got := s.Recall(Query{Project: "/p", Limit: 1}); !strings.Contains(got[0].Text, "note 1499") {
		t.Fatalf("newest lost: %v", got[0].Text[:20])
	}
}

func TestStarGivesNotesFromEveryProject(t *testing.T) {
	s := newStore(t)
	s.Add(Note{Agent: "a", Project: "/p1", Kind: "fact", Text: "one"})
	s.Add(Note{Agent: "b", Project: "/p2", Kind: "fact", Text: "two"})
	if got := s.Recall(Query{Project: "*"}); len(got) != 2 || got[0].Text != "two" {
		t.Fatalf("got %+v", got)
	}
}
