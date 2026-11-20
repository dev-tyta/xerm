package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"xerm/internal/histindex"
)

func TestHistoryListsClaudeConversationsOfTheProjectOnly(t *testing.T) {
	d, _, home := accountDaemon(t)
	proj := filepath.Join(home, "work", "app")
	os.MkdirAll(proj, 0o755)
	mk := func(cwd, sid, text string) {
		seedSession(t, filepath.Join(home, ".claude", "projects"), "Default", sid)
		p, _, _ := d.Store.TranscriptPath(sid)
		os.WriteFile(p, []byte(`{"type":"user","timestamp":"2026-11-19T10:00:00Z","cwd":"`+cwd+`","message":{"role":"user","content":"`+text+`"}}`+"\n"+
			`{"type":"assistant","timestamp":"2026-11-19T10:00:05Z","message":{"content":[{"type":"text","text":"answer to `+text+`"}],"stop_reason":"end_turn"}}`+"\n"), 0o644)
	}
	mk(proj, "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "in this repo")
	mk(filepath.Join(home, "other"), "bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee", "elsewhere")
	d.History = &histindex.Index{Cache: filepath.Join(t.TempDir(), "h.json")}
	d.History.Refresh(histindex.Sources{ClaudeDirs: []string{filepath.Join(home, ".claude")}})
	raw, err := call(t, d, "history.list", map[string]any{"cwd": proj})
	if err != nil {
		t.Fatal(err)
	}
	s := string(raw)
	if !strings.Contains(s, "in this repo") || strings.Contains(s, "elsewhere") {
		t.Fatalf("list = %s", s)
	}
	raw, err = call(t, d, "history.get", map[string]any{"sid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "limit": 5})
	var got struct {
		Turns []struct{ Role, Text string } `json:"turns"`
	}
	if err != nil || json.Unmarshal(raw, &got) != nil || len(got.Turns) != 2 || !strings.Contains(got.Turns[1].Text, "answer to in this repo") {
		t.Fatalf("get = %s err=%v", raw, err)
	}
}

func TestHistoryRejectsBadInput(t *testing.T) {
	d, _, _ := accountDaemon(t)
	if _, err := call(t, d, "history.list", map[string]any{"cwd": "relative/path"}); err == nil {
		t.Fatal("relative cwd accepted")
	}
	if _, err := call(t, d, "history.get", map[string]any{"sid": "../../etc/passwd"}); err == nil {
		t.Fatal("traversing sid accepted")
	}
	if !inProject("/a/b/c", "/a/b") || !inProject("/a/b", "/a/b/c") || inProject("/a/bc", "/a/b") {
		t.Fatal("inProject wrong")
	}
}
