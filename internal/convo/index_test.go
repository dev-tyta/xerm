package convo

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func doc(t *testing.T, name string, lines ...string) Source {
	t.Helper()
	p := filepath.Join(t.TempDir(), name+".jsonl")
	os.WriteFile(p, []byte(joinLines(lines)), 0o600)
	fi, _ := os.Stat(p)
	return Source{SID: name, Project: "proj-" + name, Path: p, Size: fi.Size(), MTime: fi.ModTime().Unix()}
}

func joinLines(ls []string) string {
	out := ""
	for _, l := range ls {
		out += l + "\n"
	}
	return out
}

func TestSearchRanksRecentFirstAndRequiresAllTerms(t *testing.T) {
	old := doc(t, "old", user("2026-11-10T10:00:00Z", "fix the upload timeout bug"))
	recent := doc(t, "recent", user("2026-11-19T10:00:00Z", "upload timeout again"), asst("2026-11-19T10:00:05Z", text("The timeout is in the upload handler.")))
	other := doc(t, "other", user("2026-11-19T11:00:00Z", "unrelated upload question"))
	ix := NewIndex()
	ix.Refresh([]Source{old, recent, other})
	hits := ix.Search("upload timeout", 10)
	if len(hits) < 2 || hits[0].SID != "recent" || hits[len(hits)-1].SID != "old" {
		t.Fatalf("hits = %+v", hits)
	}
	for _, h := range hits {
		if h.SID == "other" {
			t.Fatal("matched a doc missing one of the terms")
		}
	}
	if hits[0].Snippet == "" || hits[0].Project != "proj-recent" {
		t.Fatalf("hit = %+v", hits[0])
	}
	if got := ix.Search("", 10); len(got) != 0 {
		t.Fatal("empty query must return nothing")
	}
	if got := ix.Search("x", 10); len(got) != 0 {
		t.Fatal("one-letter queries are ignored")
	}
}

func TestIncrementalIndexOnlyReparsesChangedFiles(t *testing.T) {
	a := doc(t, "a", user("2026-11-19T10:00:00Z", "alpha topic"))
	b := doc(t, "b", user("2026-11-19T10:00:00Z", "beta topic"))
	ix := NewIndex()
	ix.Refresh([]Source{a, b})
	if ix.Parsed != 2 {
		t.Fatalf("parsed = %d", ix.Parsed)
	}
	ix.Refresh([]Source{a, b})
	if ix.Parsed != 2 {
		t.Fatalf("unchanged files were re-parsed: %d", ix.Parsed)
	}
	f, _ := os.OpenFile(a.Path, os.O_APPEND|os.O_WRONLY, 0o600)
	f.WriteString(user("2026-11-19T10:05:00Z", "gamma topic added later") + "\n")
	f.Close()
	fi, _ := os.Stat(a.Path)
	a.Size, a.MTime = fi.Size(), fi.ModTime().Unix()+1
	ix.Refresh([]Source{a, b})
	if ix.Parsed != 3 {
		t.Fatalf("changed file not re-parsed once: %d", ix.Parsed)
	}
	if h := ix.Search("gamma", 5); len(h) != 1 || h[0].SID != "a" {
		t.Fatalf("new text not searchable: %+v", h)
	}
	if h := ix.Search("alpha", 5); len(h) != 1 {
		t.Fatal("old text lost after re-parse")
	}
}

func TestIndexDropsSessionsThatDisappeared(t *testing.T) {
	a := doc(t, "a", user("2026-11-19T10:00:00Z", "alpha topic"))
	ix := NewIndex()
	ix.Refresh([]Source{a})
	ix.Refresh(nil)
	if len(ix.Search("alpha", 5)) != 0 {
		t.Fatal("stale session still searchable")
	}
}

func TestSearchLimitsAndUnparseableFilesAreSkipped(t *testing.T) {
	var srcs []Source
	for i := 0; i < 5; i++ {
		srcs = append(srcs, doc(t, fmt.Sprintf("s%d", i), user(fmt.Sprintf("2026-11-19T10:0%d:00Z", i), "common words here")))
	}
	srcs = append(srcs, Source{SID: "gone", Path: "/nonexistent/file.jsonl", Size: 1, MTime: time.Now().Unix()})
	ix := NewIndex()
	ix.Refresh(srcs)
	if got := ix.Search("common words", 3); len(got) != 3 {
		t.Fatalf("limit not applied: %d", len(got))
	}
}

func TestSnippetNeverPanicsOnCharactersThatChangeLengthWhenLowercased(t *testing.T) { // review I1
	text := strings.Repeat("Ⱥ", 290) + " needle here"
	got := snippet(text, "needle")
	if !strings.Contains(got, "needle") {
		t.Fatalf("snippet = %q", got)
	}
	if s := snippet("İİİ needle", "needle"); !strings.Contains(s, "needle") {
		t.Fatalf("snippet = %q", s)
	}
	_ = snippet("short", "zzz") // a word that is not in the text at all
}
