package convo

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func write(t *testing.T, lines ...string) string {
	t.Helper()
	p := filepath.Join(t.TempDir(), "s.jsonl")
	os.WriteFile(p, []byte(strings.Join(lines, "\n")+"\n"), 0o600)
	return p
}

func user(ts, text string) string {
	return fmt.Sprintf(`{"type":"user","timestamp":"%s","isSidechain":false,"message":{"role":"user","content":%q}}`, ts, text)
}
func toolResult(ts string) string {
	return fmt.Sprintf(`{"type":"user","timestamp":"%s","isSidechain":false,"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"x","content":"ok"}]}}`, ts)
}
func asst(ts string, blocks ...string) string {
	return fmt.Sprintf(`{"type":"assistant","timestamp":"%s","isSidechain":false,"message":{"content":[%s]}}`, ts, strings.Join(blocks, ","))
}
func text(s string) string { return fmt.Sprintf(`{"type":"text","text":%q}`, s) }
func tool(name, input string) string {
	return fmt.Sprintf(`{"type":"tool_use","id":"t","name":%q,"input":%s}`, name, input)
}

func TestGroupsToolRuns(t *testing.T) {
	p := write(t,
		user("2026-11-19T10:00:00Z", "fix the bug"),
		asst("2026-11-19T10:00:05Z", text("Looking."), tool("Read", `{"file_path":"/p/a.py"}`), tool("Read", `{"file_path":"/p/b.py"}`)),
		toolResult("2026-11-19T10:00:06Z"),
		asst("2026-11-19T10:00:10Z", tool("Bash", `{"command":"pytest"}`), tool("Bash", `{"command":"ls"}`), tool("Skill", `{"skill":"tdd"}`)),
		toolResult("2026-11-19T10:00:11Z"),
		asst("2026-11-19T10:00:20Z", text("Fixed it.")),
	)
	th, err := Load(p, 50, 0)
	if err != nil {
		t.Fatal(err)
	}
	if len(th.Turns) != 2 || th.Turns[0].Role != "user" || th.Turns[1].Role != "assistant" {
		t.Fatalf("turns = %+v", th.Turns)
	}
	a := th.Turns[1]
	if !strings.Contains(a.Text, "Looking.") || !strings.Contains(a.Text, "Fixed it.") {
		t.Fatalf("text = %q", a.Text)
	}
	got := map[string]int{}
	for _, g := range a.Tools {
		got[g.Kind] = g.Count
	}
	if got["read"] != 2 || got["command"] != 2 || got["skill"] != 1 {
		t.Fatalf("tool groups = %+v", a.Tools)
	}
	if a.Tools[0].Label() != "read 2 files" {
		t.Fatalf("label = %q", a.Tools[0].Label())
	}
}

func TestSidechainAndToolResultsAreNotTurns(t *testing.T) {
	p := write(t,
		user("2026-11-19T10:00:00Z", "hi"),
		`{"type":"user","timestamp":"2026-11-19T10:00:01Z","isSidechain":true,"message":{"role":"user","content":"sub agent chatter"}}`,
		toolResult("2026-11-19T10:00:02Z"),
		`{bad json`,
		asst("2026-11-19T10:00:03Z", text("hello")),
	)
	th, _ := Load(p, 50, 0)
	if len(th.Turns) != 2 {
		t.Fatalf("turns = %+v", th.Turns)
	}
}

func TestSummaryFilesAndCounts(t *testing.T) {
	p := write(t,
		user("2026-11-19T10:00:00Z", "refactor"),
		asst("2026-11-19T10:00:05Z",
			tool("Edit", `{"file_path":"/p/a.py","old_string":"x\ny","new_string":"x\ny\nz\nw"}`),
			tool("Write", `{"file_path":"/p/new.py","content":"1\n2\n3\n"}`),
			tool("Edit", `{"file_path":"/p/a.py","old_string":"q","new_string":"r"}`),
			tool("mcp__fs__read", `{}`),
			tool("Task", `{"description":"explore"}`)),
		asst("2026-11-19T10:00:09Z", text("Done. Should I also update the docs?")),
	)
	th, _ := Load(p, 50, 0)
	s := th.Summary
	if len(s.Files) != 2 {
		t.Fatalf("files = %+v", s.Files)
	}
	for _, f := range s.Files {
		if f.Path == "/p/a.py" && (f.Added != 5 || f.Removed != 3) {
			t.Fatalf("a.py = %+v", f)
		}
		if f.Path == "/p/new.py" && (f.Added != 3 || f.Removed != 0) {
			t.Fatalf("new.py = %+v", f)
		}
	}
	if s.ToolCalls != 5 || s.SubAgents != 1 || s.MCP["fs"] != 1 {
		t.Fatalf("summary = %+v", s)
	}
	if len(s.OpenQuestions) != 1 || !strings.Contains(s.OpenQuestions[0], "update the docs") {
		t.Fatalf("questions = %+v", s.OpenQuestions)
	}
}

func TestBigFileOnlyLoadsRequestedPage(t *testing.T) {
	p := filepath.Join(t.TempDir(), "big.jsonl")
	f, _ := os.Create(p)
	w := bufio.NewWriter(f)
	filler := user("2026-11-18T09:00:00Z", strings.Repeat("old ", 2000)) + "\n"
	for n := 0; n < 40<<20; n += len(filler) {
		w.WriteString(filler)
	}
	w.WriteString(user("2026-11-19T12:00:00Z", "recent question") + "\n")
	w.WriteString(asst("2026-11-19T12:00:05Z", text("recent answer")) + "\n")
	w.Flush()
	f.Close()
	th, err := Load(p, 2, 0)
	if err != nil {
		t.Fatal(err)
	}
	if len(th.Turns) != 2 || th.Turns[0].Text != "recent question" || th.Turns[1].Text != "recent answer" {
		t.Fatalf("turns = %+v", th.Turns)
	}
	if th.BytesRead > 10<<20 || !th.HasMore {
		t.Fatalf("read %d bytes, hasMore=%v: a page must not scan the whole file", th.BytesRead, th.HasMore)
	}
}

func TestPaginationBeforeTimestamp(t *testing.T) {
	var lines []string
	for i := 0; i < 6; i++ {
		lines = append(lines, user(fmt.Sprintf("2026-11-19T10:0%d:00Z", i), fmt.Sprintf("q%d", i)))
	}
	p := write(t, lines...)
	first, _ := Load(p, 2, 0)
	if len(first.Turns) != 2 || first.Turns[1].Text != "q5" || !first.HasMore {
		t.Fatalf("first = %+v", first.Turns)
	}
	older, _ := Load(p, 2, first.Turns[0].TS)
	if len(older.Turns) != 2 || older.Turns[1].Text != "q3" {
		t.Fatalf("older = %+v", older.Turns)
	}
}

func TestLoadNeverReadsMoreThanItsByteCap(t *testing.T) { // review C1
	p := filepath.Join(t.TempDir(), "huge.jsonl")
	f, _ := os.Create(p)
	w := bufio.NewWriter(f)
	for i := 0; i < 40; i++ { // 40 prompts, each followed by a 1 MB tool result: few turns, huge file
		w.WriteString(user("2026-11-18T09:00:00Z", fmt.Sprintf("prompt %d", i)) + "\n")
		w.WriteString(`{"type":"user","timestamp":"2026-11-18T09:00:01Z","isSidechain":false,"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"x","content":"` + strings.Repeat("A", 1<<20) + `"}]}}` + "\n")
	}
	w.Flush()
	f.Close()
	th, err := LoadCap(p, 200, 0, 4<<20)
	if err != nil {
		t.Fatal(err)
	}
	if th.BytesRead > 4<<20+1024 || !th.HasMore {
		t.Fatalf("read %d bytes with a 4 MB cap, hasMore=%v", th.BytesRead, th.HasMore)
	}
	if len(th.Turns) == 0 {
		t.Fatal("the newest turns must still come back")
	}
	if th2, _ := Load(p, 200, 0); th2.BytesRead > 9<<20 {
		t.Fatalf("default Load read %d bytes", th2.BytesRead)
	}
}

func TestOversizedLinesAreSkippedNotDecoded(t *testing.T) {
	huge := `{"type":"assistant","timestamp":"2026-11-19T10:00:00Z","message":{"content":[{"type":"text","text":"` + strings.Repeat("x", 3<<20) + `"}]}}`
	p := write(t, user("2026-11-19T09:00:00Z", "before"), huge, user("2026-11-19T11:00:00Z", "after"))
	th, err := Load(p, 10, 0)
	if err != nil || len(th.Turns) != 2 {
		t.Fatalf("turns = %d err = %v", len(th.Turns), err)
	}
}
