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
