package transcript

import (
	"encoding/json"
	"testing"

	"xerm/internal/session"
)

// rec marshals one JSONL record.
func rec(t *testing.T, m map[string]any) []byte {
	t.Helper()
	b, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func apply(t *testing.T, s *session.Session, ms ...map[string]any) {
	t.Helper()
	for _, m := range ms {
		if err := Apply(s, rec(t, m)); err != nil {
			t.Fatalf("apply: %v", err)
		}
	}
}

func user(ts, text string) map[string]any {
	return map[string]any{"type": "user", "timestamp": ts, "cwd": "/home/u/proj", "gitBranch": "main",
		"message": map[string]any{"role": "user", "content": text}}
}

func toolUse(ts, id, name string, input map[string]any) map[string]any {
	return map[string]any{"type": "assistant", "timestamp": ts,
		"message": map[string]any{"stop_reason": "tool_use", "content": []any{
			map[string]any{"type": "tool_use", "id": id, "name": name, "input": input}}}}
}

func toolResult(ts, id string) map[string]any {
	return map[string]any{"type": "user", "timestamp": ts,
		"message": map[string]any{"content": []any{
			map[string]any{"type": "tool_result", "tool_use_id": id, "content": "ok"}}}}
}

func TestApplyUserPromptSetsPromptAndWorking(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00.000Z", "fix the bug"))
	if s.Prompt != "fix the bug" || s.Turn != "working" || s.CWD != "/home/u/proj" || s.Branch != "main" {
		t.Fatalf("got %+v", s)
	}
}

func TestApplyToolUseSetsPendingAndCountsBucket(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:05Z", "t1", "Bash", map[string]any{"command": "ls -la\nfoo"}))
	if s.Pending == nil || s.Pending.ID != "t1" || s.Pending.Summary != "Bash: ls -la foo" {
		t.Fatalf("pending = %+v", s.Pending)
	}
	if s.ToolCalls != 1 {
		t.Fatalf("toolcalls = %d", s.ToolCalls)
	}
	slot := int64(s.Pending.TS) / 600
	if s.Buckets[slot] != 1 {
		t.Fatalf("buckets = %v want slot %d = 1", s.Buckets, slot)
	}
}

func TestApplyToolResultClearsPending(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:05Z", "t1", "Read", map[string]any{"file_path": "/a/b/c.go"}),
		toolResult("2026-11-19T10:00:06Z", "t1"))
	if s.Pending != nil {
		t.Fatalf("pending not cleared: %+v", s.Pending)
	}
}

func TestApplyEndTurnSetsDone(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"), map[string]any{"type": "assistant", "timestamp": "2026-11-19T10:00:09Z",
		"message": map[string]any{"stop_reason": "end_turn", "content": []any{map[string]any{"type": "text", "text": "All done."}}}})
	if s.Turn != "done" || s.Text != "All done." || s.Pending != nil {
		t.Fatalf("got turn=%q text=%q pending=%v", s.Turn, s.Text, s.Pending)
	}
}

func TestApplyTaskCreateUpdateBuildsPlan(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "TaskCreate", map[string]any{"subject": "Write tests"}),
		toolUse("2026-11-19T10:00:02Z", "b", "TaskUpdate", map[string]any{"taskId": "1", "status": "completed"}))
	if len(s.Tasks) != 1 || s.Tasks[0].Subject != "Write tests" || s.Tasks[0].Status != "completed" {
		t.Fatalf("tasks = %+v", s.Tasks)
	}
}

func TestApplyTodoWriteReplacesPlan(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "TaskCreate", map[string]any{"subject": "old"}),
		toolUse("2026-11-19T10:00:02Z", "b", "TodoWrite", map[string]any{"todos": []any{
			map[string]any{"content": "one", "status": "pending"},
			map[string]any{"content": "two", "status": "in_progress"}}}))
	if len(s.Tasks) != 2 || s.Tasks[1].Subject != "two" || s.Tasks[1].Status != "in_progress" {
		t.Fatalf("tasks = %+v", s.Tasks)
	}
}

func TestApplyIgnoresSidechain(t *testing.T) {
	var s session.Session
	m := user("2026-11-19T10:00:00Z", "sub-agent chatter")
	m["isSidechain"] = true
	apply(t, &s, m)
	if s.Prompt != "" {
		t.Fatalf("sidechain leaked: %+v", s)
	}
}

func TestApplyKeepsFirstCWDOnly(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "one"))
	m := user("2026-11-19T10:01:00Z", "two")
	m["cwd"] = "/elsewhere"
	apply(t, &s, m)
	if s.CWD != "/home/u/proj" {
		t.Fatalf("cwd drifted to %q", s.CWD)
	}
}

func TestApplyAITitle(t *testing.T) {
	var s session.Session
	apply(t, &s, map[string]any{"type": "ai-title", "aiTitle": "Fix the parser"})
	if s.Title != "Fix the parser" {
		t.Fatalf("title = %q", s.Title)
	}
}
