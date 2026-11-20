package histindex

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func write(t *testing.T, p, s string) {
	os.MkdirAll(filepath.Dir(p), 0o755)
	if err := os.WriteFile(p, []byte(s), 0o644); err != nil {
		t.Fatal(err)
	}
}

func fixture(t *testing.T) (Sources, string) {
	home := t.TempDir()
	write(t, filepath.Join(home, ".claude", "projects", "-p-app", "11111111-aaaa.jsonl"),
		`{"type":"permission-mode","mode":"default"}`+"\n"+
			`{"type":"user","timestamp":"2026-11-01T10:00:00Z","cwd":"/p/app","isSidechain":false,"message":{"role":"user","content":"add login to the app"}}`+"\n"+
			`{"type":"assistant","timestamp":"2026-11-01T10:05:00Z","message":{"content":[{"type":"text","text":"Login added and tested."}]}}`+"\n"+
			`{"type":"ai-title","aiTitle":"Add login"}`+"\n")
	write(t, filepath.Join(home, ".claude-work", "projects", "-p-other", "22222222-bbbb.jsonl"),
		`{"type":"user","timestamp":"2026-10-01T10:00:00Z","cwd":"/p/other","message":{"role":"user","content":[{"type":"text","text":"fix the other bug"}]}}`+"\n")
	write(t, filepath.Join(home, ".gemini", "tmp", "app", ".project_root"), "/p/app\n")
	write(t, filepath.Join(home, ".gemini", "tmp", "app", "chats", "session-1.jsonl"),
		`{"sessionId":"g-1","startTime":"2026-09-01T09:00:00Z","kind":"main"}`+"\n"+
			`{"type":"info","content":"noise"}`+"\n"+
			`{"type":"user","timestamp":"2026-09-01T09:01:00Z","content":[{"text":"rewrite the parser in gemini"}]}`+"\n"+
			`{"type":"gemini","timestamp":"2026-09-01T09:02:00Z","content":"Parser rewritten."}`+"\n")
	write(t, filepath.Join(home, ".gemini", "tmp", "app", "chats", "session-empty.jsonl"), `{"sessionId":"g-2","startTime":"2026-09-02T09:00:00Z"}`+"\n")
	write(t, filepath.Join(home, ".codex", "session_index.jsonl"), `{"id":"c-1","thread_name":"Normalize trade timestamps","updated_at":"2026-03-06T11:53:51.9Z"}`+"\n")
	write(t, filepath.Join(home, ".gemini", "antigravity-cli", "history.jsonl"),
		`{"display":"first agy question","timestamp":1781250361531,"workspace":"/p/app","conversationId":"a-1"}`+"\n"+
			`{"display":"second agy message","timestamp":1781250461531,"workspace":"/p/app","conversationId":"a-1"}`+"\n")
	s := DefaultSources(home)
	s.OpenCodeDB = ""
	return s, home
}

func TestEveryAgentsConversationsAreListedNewestFirst(t *testing.T) {
	src, _ := fixture(t)
	if len(src.ClaudeDirs) != 2 {
		t.Fatalf("claude dirs = %v", src.ClaudeDirs)
	}
	all := Build(src, nil)
	by := map[string]Entry{}
	for _, e := range all {
		by[e.SID] = e
	}
	c := by["11111111-aaaa"]
	if c.Agent != "claude" || c.CWD != "/p/app" || c.Title != "Add login" || c.Asked != "add login to the app" || c.Last != "Login added and tested." || c.LastTS == 0 {
		t.Fatalf("claude = %+v", c)
	}
	if o := by["22222222-bbbb"]; o.Asked != "fix the other bug" || o.CWD != "/p/other" {
		t.Fatalf("second account = %+v", o)
	}
	if g := by["g-1"]; g.Agent != "gemini" || g.CWD != "/p/app" || g.Asked != "rewrite the parser in gemini" || g.Last != "Parser rewritten." {
		t.Fatalf("gemini = %+v", g)
	}
	if _, ok := by["g-2"]; ok {
		t.Fatal("a Gemini session with no user message was listed")
	}
	if x := by["c-1"]; x.Agent != "codex" || x.Title != "Normalize trade timestamps" {
		t.Fatalf("codex = %+v", x)
	}
	if a := by["a-1"]; a.Agent != "agy" || a.Asked != "first agy question" || a.Last != "second agy message" || a.CWD != "/p/app" {
		t.Fatalf("agy = %+v", a)
	}
	for i := 1; i < len(all); i++ {
		if all[i].LastTS > all[i-1].LastTS {
			t.Fatal("not newest first")
		}
	}
}

func TestFindFiltersByProjectTextAgentAndAge(t *testing.T) {
	src, _ := fixture(t)
	all := Build(src, nil)
	now := time.Date(2026, 11, 2, 0, 0, 0, 0, time.UTC)
	if got := Find(all, Filter{CWD: "/p/app"}, now); len(got) != 3 { // claude, gemini, agy
		t.Fatalf("project = %d", len(got))
	}
	if got := Find(all, Filter{Text: "parser GEMINI"}, now); len(got) != 1 || got[0].SID != "g-1" {
		t.Fatalf("text = %+v", got)
	}
	if got := Find(all, Filter{Agent: "codex"}, now); len(got) != 1 {
		t.Fatalf("agent = %+v", got)
	}
	if got := Find(all, Filter{Days: 5, CWD: "/p/app"}, now); len(got) != 1 || got[0].Agent != "claude" {
		t.Fatalf("days = %+v", got)
	}
}

func TestUnchangedFilesAreNotReadAgain(t *testing.T) {
	src, home := fixture(t)
	first := Build(src, nil)
	p := filepath.Join(home, ".claude", "projects", "-p-app", "11111111-aaaa.jsonl")
	var cached Entry
	for _, e := range first {
		if e.Path == p {
			cached = e
		}
	}
	cached.Title = "FROM CACHE"
	again := Build(src, []Entry{cached})
	for _, e := range again {
		if e.Path == p && e.Title != "FROM CACHE" {
			t.Fatal("an unchanged file was parsed again")
		}
	}
	os.WriteFile(p, []byte(strings.Replace(`{"type":"user","timestamp":"2026-11-03T10:00:00Z","cwd":"/p/app","message":{"role":"user","content":"changed"}}`+"\n", "x", "x", 1)), 0o644)
	for _, e := range Build(src, []Entry{cached}) {
		if e.Path == p && e.Asked != "changed" {
			t.Fatalf("a changed file was not read again: %+v", e)
		}
	}
}

func TestCacheFileSurvivesARestart(t *testing.T) {
	src, home := fixture(t)
	ix := &Index{Cache: filepath.Join(home, "cache", "history.json")}
	if n := ix.Refresh(src); n < 5 {
		t.Fatalf("n = %d", n)
	}
	ix2 := &Index{Cache: ix.Cache}
	if len(ix2.All()) != len(ix.All()) {
		t.Fatal("the saved list was not loaded")
	}
}

func TestHugeTranscriptsOnlyCostTheirEnds(t *testing.T) {
	home := t.TempDir()
	p := filepath.Join(home, ".claude", "projects", "-p", "33333333-cccc.jsonl")
	big := `{"type":"user","timestamp":"2026-11-01T10:00:00Z","cwd":"/p","message":{"role":"user","content":"start of a huge one"}}` + "\n" +
		strings.Repeat(`{"type":"user","message":{"content":[{"type":"tool_result","content":"`+strings.Repeat("x", 2000)+`"}]}}`+"\n", 3000) +
		`{"type":"assistant","timestamp":"2026-11-02T10:00:00Z","message":{"content":[{"type":"text","text":"the very end"}]}}` + "\n"
	write(t, p, big)
	all := Build(Sources{ClaudeDirs: []string{filepath.Join(home, ".claude")}}, nil)
	if len(all) != 1 || all[0].Asked != "start of a huge one" || all[0].Last != "the very end" || all[0].Size < 5<<20 {
		t.Fatalf("all = %+v", all)
	}
}

func TestGeminiServerSessionsKeepRealQuestionsButNotTheSetupText(t *testing.T) {
	home := t.TempDir()
	write(t, filepath.Join(home, ".gemini", "tmp", "p", "chats", "s1.jsonl"),
		`{"sessionId":"a2a-server","startTime":"2026-10-07T09:05:00Z"}`+"\n"+
			`{"$set":{"messages":[{"type":"user","timestamp":"2026-10-07T09:05:01Z","content":[{"text":"<session_context>\nThis is the Gemini CLI."}]}]}}`+"\n")
	write(t, filepath.Join(home, ".gemini", "tmp", "p", "chats", "s2.jsonl"),
		`{"sessionId":"a2a-server","startTime":"2026-10-08T09:05:00Z"}`+"\n"+
			`{"$set":{"messages":[{"type":"user","timestamp":"2026-10-08T09:05:01Z","content":[{"text":"<session_context>setup"}]},{"type":"user","timestamp":"2026-10-08T09:06:00Z","content":[{"text":"please review the billing code"}]},{"type":"gemini","timestamp":"2026-10-08T09:07:00Z","content":"Reviewed: two issues."}]}}`+"\n")
	all := Build(Sources{GeminiTmp: filepath.Join(home, ".gemini", "tmp")}, nil)
	if len(all) != 1 || all[0].Asked != "please review the billing code" || all[0].Last != "Reviewed: two issues." || !strings.HasPrefix(all[0].SID, "gemini-") {
		t.Fatalf("all = %+v", all)
	}
}

func TestTheSameConversationReachedThroughTwoFoldersIsListedOnce(t *testing.T) {
	home := t.TempDir()
	line := `{"type":"user","timestamp":"2026-11-01T10:00:00Z","cwd":"/p","message":{"role":"user","content":"hello there"}}` + "\n"
	write(t, filepath.Join(home, ".claude", "projects", "-p", "44444444-dddd.jsonl"), line)
	write(t, filepath.Join(home, ".claude", "projects", "-p-linked", "44444444-dddd.jsonl"), line)
	if all := Build(Sources{ClaudeDirs: []string{filepath.Join(home, ".claude")}}, nil); len(all) != 1 {
		t.Fatalf("all = %d", len(all))
	}
}
