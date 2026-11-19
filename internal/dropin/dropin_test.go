package dropin

import (
	"os"
	"path/filepath"
	"testing"
	"time"

	"xerm/internal/session"
)

func write(t *testing.T, dir, name, body string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestDropinReportsAgentAndTasks(t *testing.T) {
	dir := t.TempDir()
	now := time.Unix(2_000_000, 0)
	write(t, dir, "a.json", `{"agent":"gemini","id":"g1","cwd":"/home/u/proj","status":"working","title":"Refactor","now":"Edit a.py","updated":1999990,
	  "tasks":[{"subject":"t1","status":"completed"}],"resume":"gemini --resume latest"}`)
	got := Read(dir, now, 12)
	if len(got) != 1 {
		t.Fatalf("got %d views", len(got))
	}
	v := got[0]
	if v.Agent != "gemini" || v.SID != "g1" || v.Project != "proj" || v.Status != session.Working || v.AgeSec != 10 ||
		v.Now == nil || v.Now.Summary != "Edit a.py" || len(v.Tasks) != 1 || v.ResumeCmd != "gemini --resume latest" {
		t.Fatalf("view = %+v", v)
	}
}

func TestDropinStatusDowngrade(t *testing.T) {
	dir := t.TempDir()
	now := time.Unix(2_000_000, 0)
	write(t, dir, "a.json", `{"agent":"x","cwd":"/p","status":"working","updated":1999870}`) // 130 s old
	if got := Read(dir, now, 12); len(got) != 1 || got[0].Status != session.Waiting {
		t.Fatalf("got %+v", got)
	}
}

func TestDropinBadJSONIgnored(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "bad.json", `{not json`)
	write(t, dir, "nocwd.json", `{"agent":"x","status":"working","updated":1999999}`)
	if got := Read(dir, time.Unix(2_000_000, 0), 12); len(got) != 0 {
		t.Fatalf("expected none, got %+v", got)
	}
}

func TestUnsafeIDFallsBackToFileName(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "safe-name.json", `{"id":"../../.claude/CLAUDE","agent":"x","cwd":"/p","status":"working","updated":1999999}`)
	got := Read(dir, time.Unix(2_000_000, 0), 12)
	if len(got) != 1 || got[0].SID != "safe-name" {
		t.Fatalf("sid = %+v", got)
	}
}
