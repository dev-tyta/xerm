package handoff

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/session"
)

var now = time.Date(2026, 11, 19, 20, 12, 0, 0, time.UTC)

func sample() session.View {
	return session.View{
		SID: "3f2a", Project: "clipxt", CWD: "/home/u/clipxt", Branch: "main", ResumeCmd: "cd '/home/u/clipxt' && claude --resume 3f2a",
		Now:   &session.Pending{Summary: "Bash: pytest -q"},
		Text:  "I updated the uploader.\nShould we keep the old transcode path?\nNext I will run the suite.",
		Files: []string{"src/app.py", "tests/test_db.py"},
		Tasks: []session.Task{{Subject: "Fix timeout", Status: "completed"}, {Subject: "Run suite", Status: "in_progress"}, {Subject: "Render clips", Status: "pending"}},
	}
}

func TestBuildContainsPlanProgressAndLastAction(t *testing.T) {
	out := Build(sample(), GitInfo{}, now)
	for _, want := range []string{"# Handoff: clipxt", "Plan 1 of 3 done", "Bash: pytest -q"} {
		if !strings.Contains(out, want) {
			t.Errorf("missing %q in:\n%s", want, out)
		}
	}
}

func TestBuildListsOnlyCompletedTasksUnderDone(t *testing.T) {
	out := Build(sample(), GitInfo{}, now)
	done := between(out, "## Done", "## In progress")
	if !strings.Contains(done, "Fix timeout") || strings.Contains(done, "Run suite") || strings.Contains(done, "Render clips") {
		t.Fatalf("done section = %q", done)
	}
	if !strings.Contains(between(out, "## In progress", "## Next"), "Run suite") {
		t.Fatal("in-progress task missing")
	}
	if !strings.Contains(between(out, "## Next", "## Files changed"), "Render clips") {
		t.Fatal("pending task missing from Next")
	}
}

func TestBuildIncludesResumeCommand(t *testing.T) {
	if out := Build(sample(), GitInfo{}, now); !strings.Contains(out, "claude --resume 3f2a") {
		t.Fatalf("no resume command:\n%s", out)
	}
}

func TestBuildExtractsOpenQuestionsFromLastMessage(t *testing.T) {
	out := Build(sample(), GitInfo{}, now)
	q := between(out, "## Open questions", "## Resume")
	if !strings.Contains(q, "Should we keep the old transcode path?") || strings.Contains(q, "Next I will run") {
		t.Fatalf("questions = %q", q)
	}
}

func TestBuildWithNoPlanStillValid(t *testing.T) {
	v := session.View{SID: "x", Project: "p", CWD: "/p", ResumeCmd: "claude --resume x"}
	out := Build(v, GitInfo{}, now)
	if !strings.Contains(out, "no plan recorded") || !strings.Contains(out, "## Resume") {
		t.Fatalf("out:\n%s", out)
	}
}

func TestBuildIncludesGitInfoAndDirtyFiles(t *testing.T) {
	out := Build(sample(), GitInfo{Branch: "feat/up", Dirty: []string{" M src/app.py", "?? new.txt"}}, now)
	if !strings.Contains(out, "feat/up") || !strings.Contains(out, "new.txt") {
		t.Fatalf("git info missing:\n%s", out)
	}
}

func TestWriteKeepsPreviousFile(t *testing.T) {
	dir := t.TempDir()
	p, err := Write(dir, "first")
	if err != nil || filepath.Base(p) != "HANDOFF.md" {
		t.Fatalf("p=%q err=%v", p, err)
	}
	if _, err := Write(dir, "second"); err != nil {
		t.Fatal(err)
	}
	cur, _ := os.ReadFile(filepath.Join(dir, "HANDOFF.md"))
	prev, _ := os.ReadFile(filepath.Join(dir, "HANDOFF.md.prev"))
	if string(cur) != "second" || string(prev) != "first" {
		t.Fatalf("cur=%q prev=%q", cur, prev)
	}
}

func between(s, a, b string) string {
	i := strings.Index(s, a)
	j := strings.Index(s, b)
	if i < 0 || j < i {
		return ""
	}
	return s[i:j]
}
