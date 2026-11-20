package transcript

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"xerm/internal/session"
)

func appendFile(t *testing.T, path, s string) {
	t.Helper()
	f, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if _, err := f.WriteString(s); err != nil {
		t.Fatal(err)
	}
}

func userLine(ts, text string) string {
	return fmt.Sprintf(`{"type":"user","timestamp":"%s","cwd":"/p","message":{"content":%q}}`+"\n", ts, text)
}

func TestPollReadsOnlyNewLines(t *testing.T) {
	p := filepath.Join(t.TempDir(), "s.jsonl")
	appendFile(t, p, userLine("2026-11-19T10:00:00Z", "first"))
	r, s := NewReader(p), &session.Session{}
	if ch, err := r.Poll(s); err != nil || !ch || s.Prompt != "first" {
		t.Fatalf("poll1 ch=%v err=%v prompt=%q", ch, err, s.Prompt)
	}
	if ch, _ := r.Poll(s); ch {
		t.Fatal("poll2 reported change without new data")
	}
	appendFile(t, p, userLine("2026-11-19T10:01:00Z", "second"))
	if ch, _ := r.Poll(s); !ch || s.Prompt != "second" {
		t.Fatalf("poll3 prompt=%q", s.Prompt)
	}
}

func TestPollIgnoresPartialLastLine(t *testing.T) { // Review Focus 1
	p := filepath.Join(t.TempDir(), "s.jsonl")
	full := userLine("2026-11-19T10:00:00Z", "half written")
	appendFile(t, p, full[:len(full)/2])
	r, s := NewReader(p), &session.Session{}
	if ch, _ := r.Poll(s); ch || s.Prompt != "" {
		t.Fatalf("partial line applied: ch=%v prompt=%q", ch, s.Prompt)
	}
	appendFile(t, p, full[len(full)/2:])
	if ch, _ := r.Poll(s); !ch || s.Prompt != "half written" {
		t.Fatalf("completed line not applied: prompt=%q", s.Prompt)
	}
}

func TestPollBigFileReadsHeadAndTail(t *testing.T) { // Review Focus 2
	p := filepath.Join(t.TempDir(), "big.jsonl")
	f, err := os.Create(p)
	if err != nil {
		t.Fatal(err)
	}
	w := bufio.NewWriter(f)
	w.WriteString(`{"type":"ai-title","aiTitle":"Big session"}` + "\n")
	w.WriteString(userLine("2026-11-19T09:00:00Z", "early prompt"))
	filler := `{"type":"attachment","pad":"` + strings.Repeat("x", 1000) + `"}` + "\n"
	for written := 0; written < 40<<20; written += len(filler) {
		w.WriteString(filler)
	}
	w.WriteString(`{"type":"assistant","timestamp":"2026-11-19T11:00:00Z","message":{"stop_reason":"tool_use","content":[{"type":"tool_use","id":"t9","name":"TaskCreate","input":{"subject":"in the tail"}}]}}` + "\n")
	w.WriteString(userLine("2026-11-19T12:00:00Z", "latest prompt"))
	w.Flush()
	f.Close()

	s := &session.Session{}
	r := NewReader(p)
	if _, err := r.Poll(s); err != nil {
		t.Fatal(err)
	}
	if limit := int64(HeadBytes + 2*TailBytes + 4096); r.BytesRead > limit {
		t.Fatalf("read %d bytes of a 40 MB file, limit %d", r.BytesRead, limit)
	}
	if s.CWD != "/p" || s.Title != "Big session" || s.FirstTS == 0 {
		t.Fatalf("head metadata lost: cwd=%q title=%q first=%v", s.CWD, s.Title, s.FirstTS)
	}
	if s.Prompt != "latest prompt" {
		t.Fatalf("tail not read: prompt=%q", s.Prompt)
	}
}

func TestPollTruncatedFileRestarts(t *testing.T) {
	p := filepath.Join(t.TempDir(), "s.jsonl")
	appendFile(t, p, userLine("2026-11-19T10:00:00Z", "a long first prompt to make the file big"))
	r, s := NewReader(p), &session.Session{}
	r.Poll(s)
	if err := os.WriteFile(p, []byte(userLine("2026-11-19T11:00:00Z", "b")), 0o644); err != nil {
		t.Fatal(err)
	}
	if ch, _ := r.Poll(s); !ch || s.Prompt != "b" {
		t.Fatalf("restart failed: prompt=%q", s.Prompt)
	}
}

func TestAttachmentHooksAreCountedWithoutDecodingTheWholeLine(t *testing.T) {
	big := strings.Repeat("x", 300000)
	data := []byte(`{"parentUuid":"p","isSidechain":false,"attachment":{"type":"hook_success","hookName":"PostToolUse:Bash","stdout":"` + big + `"}}` + "\n" +
		`{"parentUuid":"p","attachment":{"type":"hook_success","hookName":"PostToolUse:Bash"}}` + "\n" +
		`{"parentUuid":"p","attachment":{"type":"queued_command","prompt":"x"}}` + "\n" +
		`{"parentUuid":"p","attachment":{"type":"hook_success","hookName":"Bad\"Name"}}` + "\n")
	s := &session.Session{}
	feed(s, data)
	if s.Method.Hooks["PostToolUse:Bash"] != 2 {
		t.Fatalf("hooks = %v", s.Method.Hooks)
	}
	if n, ok := attachmentHook([]byte(`{"type":"assistant","message":{}}`)); ok || n != "" {
		t.Fatal("a normal line was treated as an attachment")
	}
}

// bigResult builds a tool-result record shaped like Claude's, with a huge output.
func bigResult(toolID, ts, cwd, branch string, size int) []byte {
	return []byte(`{"parentUuid":"c504582f-761c-42a2-8456-ba40516af691","isSidechain":false,"promptId":"9de573e7-9aeb-46aa-af52-9f797d9b6473","type":"user","message":{"role":"user","content":[{"tool_use_id":"` + toolID +
		`","type":"tool_result","content":"` + strings.Repeat("o\\n", size) + `"}]},"uuid":"11111111-2222-3333-4444-555555555555","timestamp":"` + ts +
		`","toolUseResult":{"stdout":"` + strings.Repeat("x", size) + `"},"sourceToolAssistantUUID":"c504582f-761c-42a2-8456-ba40516af691","session_id":"s","userType":"external","cwd":"` + cwd +
		`","sessionId":"0d0b","version":"2.1.328","gitBranch":"` + branch + `","slug":"x"}`)
}

func TestFastToolResultGivesTheSameStateAsAFullDecode(t *testing.T) {
	cases := [][]byte{
		bigResult("toolu_A", "2026-11-19T13:00:05.123Z", "/home/u/p", "main", 40000),
		bigResult("toolu_A", "2026-11-19T13:00:05.123Z", "/home/u/p", "HEAD", 40000),
		bigResult("toolu_B", "2026-11-19T13:00:09.000Z", "/home/u/q", "feat/x", 90000), // a different tool: pending stays
	}
	for i, line := range cases {
		mk := func() *session.Session {
			return &session.Session{Pending: &session.Pending{ID: "toolu_A", Summary: "Bash: ls"}}
		}
		full, fast := mk(), mk()
		if err := Apply(full, line); err != nil {
			t.Fatal(err)
		}
		if !applyToolResult(fast, line) {
			t.Fatalf("case %d: fast path declined a line it should handle", i)
		}
		if full.LastTS != fast.LastTS || full.FirstTS != fast.FirstTS || full.CWD != fast.CWD || full.Branch != fast.Branch ||
			(full.Pending == nil) != (fast.Pending == nil) || full.Prompt != fast.Prompt || full.Turn != fast.Turn {
			t.Fatalf("case %d differs:\nfull=%+v\nfast=%+v", i, full, fast)
		}
	}
}

func TestFastToolResultDeclinesAnythingUnusual(t *testing.T) {
	s := &session.Session{}
	ok := bigResult("toolu_A", "2026-11-19T13:00:05Z", "/p", "main", 20000)
	for name, line := range map[string][]byte{
		"two results": []byte(strings.Replace(string(ok), `"toolUseResult"`, `"x":{"type":"tool_result"},"toolUseResult"`, 1)),
		"sidechain":   []byte(strings.Replace(string(ok), `"isSidechain":false`, `"isSidechain":true`, 1)),
		"a prompt":    []byte(`{"isSidechain":false,"type":"user","message":{"role":"user","content":"` + strings.Repeat("hello ", 20000) + `"},"uuid":"11111111-2222-3333-4444-555555555555","timestamp":"2026-11-19T13:00:05Z"}`),
		"no uuid key": []byte(strings.Replace(string(ok), `"uuid":"11111111-2222-3333-4444-555555555555",`, ``, 1)),
	} {
		if applyToolResult(s, line) {
			t.Fatalf("%s: handled by the fast path", name)
		}
	}
}

func TestFeedUsesTheFastPathAndStillClearsThePending(t *testing.T) {
	s := &session.Session{Pending: &session.Pending{ID: "toolu_A"}}
	feed(s, bigResult("toolu_A", "2026-11-19T13:00:05Z", "/p", "main", 30000))
	if s.Pending != nil || s.CWD != "/p" || s.LastTS == 0 {
		t.Fatalf("s = %+v", s)
	}
}

func TestHookNameAfterALargeFieldIsStillCounted(t *testing.T) { // review
	s := &session.Session{}
	feed(s, []byte(`{"attachment":{"type":"hook_additional_context","content":"`+strings.Repeat("c", 5000)+`","hookName":"Stop"}}`+"\n"))
	if s.Method.Hooks["Stop"] != 1 {
		t.Fatalf("hooks = %v", s.Method.Hooks)
	}
}
