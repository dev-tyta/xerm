package store

import (
	"encoding/json"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/session"
)

// fixedNow matches NOW in tools/gen_testdata.py (2026-11-19T10:10:00Z).
var fixedNow = time.Date(2026, 11, 19, 10, 10, 0, 0, time.UTC)

type golden struct {
	SID       string `json:"sid"`
	Agent     string `json:"agent"`
	Project   string `json:"project"`
	CWD       string `json:"cwd"`
	Branch    string `json:"branch"`
	Title     string `json:"title"`
	Status    string `json:"status"`
	ToolCalls int    `json:"tool_calls"`
	Tasks     []struct {
		Subject string `json:"subject"`
		Status  string `json:"status"`
	} `json:"tasks"`
	Now      *string `json:"now"`
	Activity []int   `json:"activity"`
	FirstTS  int64   `json:"first_ts"`
	LastTS   int64   `json:"last_ts"`
	Age      int     `json:"age"`
}

// freshCopy copies fixtures to a temp dir with recent mtimes so the staleness cutoff never skips them.
func freshCopy(t *testing.T, src string) string {
	t.Helper()
	dst := t.TempDir()
	err := filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(src, p)
		if d.IsDir() {
			return os.MkdirAll(filepath.Join(dst, rel), 0o755)
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		out := filepath.Join(dst, rel)
		if err := os.WriteFile(out, b, 0o644); err != nil {
			return err
		}
		return os.Chtimes(out, fixedNow.Add(-time.Hour), fixedNow.Add(-time.Hour))
	})
	if err != nil {
		t.Fatal(err)
	}
	return dst
}

func TestScanMatchesPythonGolden(t *testing.T) {
	root := freshCopy(t, "../../testdata/transcripts")
	st := New(root, t.TempDir())
	views := st.Scan(fixedNow, 12)

	files, _ := filepath.Glob("../../testdata/golden/*.json")
	if len(files) == 0 {
		t.Fatal("no goldens found")
	}
	if len(views) != len(files) {
		t.Fatalf("got %d sessions, golden has %d", len(views), len(files))
	}
	bySID := map[string]session.View{}
	for _, v := range views {
		bySID[v.SID] = v
	}
	for _, f := range files {
		var g golden
		b, _ := os.ReadFile(f)
		if err := json.Unmarshal(b, &g); err != nil {
			t.Fatal(err)
		}
		v, ok := bySID[g.SID]
		if !ok {
			t.Errorf("%s: missing session", g.SID)
			continue
		}
		if v.Agent != g.Agent || v.Project != g.Project || v.CWD != g.CWD || v.Branch != g.Branch || v.Title != g.Title ||
			string(v.Status) != g.Status || v.ToolCalls != g.ToolCalls || v.FirstTS != g.FirstTS || v.LastTS != g.LastTS || v.AgeSec != g.Age {
			t.Errorf("%s: scalar mismatch\n got %+v\nwant %+v", g.Project, v, g)
		}
		if len(v.Tasks) != len(g.Tasks) {
			t.Errorf("%s: tasks %v want %v", g.Project, v.Tasks, g.Tasks)
		} else {
			for i := range g.Tasks {
				if v.Tasks[i].Subject != g.Tasks[i].Subject || v.Tasks[i].Status != g.Tasks[i].Status {
					t.Errorf("%s: task %d %v want %v", g.Project, i, v.Tasks[i], g.Tasks[i])
				}
			}
		}
		if (g.Now == nil) != (v.Now == nil) || (g.Now != nil && *g.Now != v.Now.Summary) {
			t.Errorf("%s: now %v want %v", g.Project, v.Now, g.Now)
		}
		if len(v.Activity) != len(g.Activity) {
			t.Errorf("%s: activity length %d want %d", g.Project, len(v.Activity), len(g.Activity))
		} else {
			for i := range g.Activity {
				if v.Activity[i] != g.Activity[i] {
					t.Errorf("%s: activity[%d]=%d want %d", g.Project, i, v.Activity[i], g.Activity[i])
				}
			}
		}
	}
}

func TestScanSortsNeedsYouFirst(t *testing.T) {
	st := New(freshCopy(t, "../../testdata/transcripts"), t.TempDir())
	views := st.Scan(fixedNow, 12)
	if len(views) < 2 || views[0].Status != session.Waiting {
		t.Fatalf("first = %+v", views[0])
	}
	rank := map[session.Status]int{session.Waiting: 0, session.Working: 1, session.Done: 2, session.Idle: 3}
	for i := 1; i < len(views); i++ {
		if rank[views[i-1].Status] > rank[views[i].Status] {
			t.Fatalf("not sorted by status: %v then %v", views[i-1].Status, views[i].Status)
		}
	}
}

func TestScanSkipsSessionsWithoutPromptOrCWD(t *testing.T) { // Review Focus 3
	st := New(freshCopy(t, "../../testdata/transcripts"), t.TempDir())
	views := st.Scan(fixedNow, 12)
	if len(views) != 4 {
		t.Fatalf("got %d sessions, want exactly the 4 complete ones", len(views))
	}
	for _, v := range views {
		for _, bad := range []string{"55555555", "66666666", "77777777"} {
			if strings.HasPrefix(v.SID, bad) {
				t.Fatalf("incomplete session %s was listed", v.SID)
			}
		}
	}
}

func TestScanDropsVanishedFiles(t *testing.T) {
	root := freshCopy(t, "../../testdata/transcripts")
	st := New(root, t.TempDir())
	before := len(st.Scan(fixedNow, 12))
	m, _ := filepath.Glob(filepath.Join(root, "*work*", "*.jsonl"))
	os.Remove(m[0])
	if after := len(st.Scan(fixedNow, 12)); after != before-1 {
		t.Fatalf("before %d after %d", before, after)
	}
}

func TestResumeCmdQuotesCWD(t *testing.T) {
	v := buildView("sid1", &session.Session{CWD: "/p/it's here", LastTS: 100}, 200)
	want := `cd '/p/it'\''s here' && claude --resume sid1`
	if v.ResumeCmd != want {
		t.Fatalf("resume = %q, want %q", v.ResumeCmd, want)
	}
}

func TestBackfillGroupsSlotsByProject(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "p1")
	os.MkdirAll(dir, 0o755)
	now := time.Date(2026, 11, 19, 12, 0, 0, 0, time.UTC)
	ts := now.Add(-26 * time.Hour).Format(time.RFC3339)
	os.WriteFile(filepath.Join(dir, "a.jsonl"), []byte(`{"timestamp":"`+ts+`","cwd":"/home/u/demo"}`+"\n"), 0o600)
	got := New(root, t.TempDir()).Backfill(now, 7)
	if len(got["demo"]) != 1 {
		t.Fatalf("got = %v", got)
	}
}

func TestAccountsHaveSeparateRootsAndLabelTheirViews(t *testing.T) {
	a, b := t.TempDir(), t.TempDir()
	now := time.Date(2026, 11, 19, 12, 0, 0, 0, time.UTC)
	ts := now.Add(-time.Hour).Format(time.RFC3339)
	line := `{"type":"user","timestamp":"` + ts + `","cwd":"/home/u/p","message":{"role":"user","content":"hello"}}` + "\n"
	for _, r := range []struct{ root, sid string }{{a, "sid-a"}, {b, "sid-b"}} {
		os.MkdirAll(filepath.Join(r.root, "p"), 0o755)
		os.WriteFile(filepath.Join(r.root, "p", r.sid+".jsonl"), []byte(line), 0o600)
		os.Chtimes(filepath.Join(r.root, "p", r.sid+".jsonl"), now, now)
	}
	st := New(a, t.TempDir())
	st.SetRoots([]Root{{a, "Default", "default"}, {b, "Work", "work"}})
	got := map[string]string{}
	for _, v := range st.Scan(now, 12) {
		got[v.SID] = v.Account
	}
	if got["sid-a"] != "Default" || got["sid-b"] != "Work" {
		t.Fatalf("accounts = %v", got)
	}
	if p, acct, ok := st.TranscriptPath("sid-b"); !ok || acct != "Work" || !strings.HasSuffix(p, "sid-b.jsonl") {
		t.Fatalf("path=%s acct=%s ok=%v", p, acct, ok)
	}
}

func TestFolderListingIsReusedForTheConfiguredTimeOnly(t *testing.T) {
	root := t.TempDir()
	st := New(root, t.TempDir())
	st.GlobEvery = 10 * time.Second
	proj := filepath.Join(root, "-p")
	os.MkdirAll(proj, 0o755)
	write := func(name string) {
		os.WriteFile(filepath.Join(proj, name+".jsonl"), []byte(`{"type":"user","timestamp":"2026-11-19T10:00:00Z","cwd":"/p","message":{"role":"user","content":"hi"}}`+"\n"+
			`{"type":"assistant","timestamp":"2026-11-19T10:00:05Z","message":{"content":[{"type":"text","text":"ok"}],"stop_reason":"end_turn"}}`+"\n"), 0o644)
	}
	now := time.Date(2026, 11, 19, 10, 1, 0, 0, time.UTC)
	write("a")
	if v := st.Scan(now, 12); len(v) != 1 {
		t.Fatalf("first scan: %d views", len(v))
	}
	write("b")
	if v := st.Scan(now.Add(3*time.Second), 12); len(v) != 1 {
		t.Fatalf("a new file appeared inside the reuse window: %d views", len(v))
	}
	if v := st.Scan(now.Add(11*time.Second), 12); len(v) != 2 {
		t.Fatalf("a new file was not found after the window: %d views", len(v))
	}
	st2 := New(root, t.TempDir()) // default: no reuse, as before
	if v := st2.Scan(now, 12); len(v) != 2 {
		t.Fatalf("default store: %d views", len(v))
	}
	write("c")
	if v := st2.Scan(now, 12); len(v) != 3 {
		t.Fatalf("default store must see new files at once: %d views", len(v))
	}
}
