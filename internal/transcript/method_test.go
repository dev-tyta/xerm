package transcript

import (
	"testing"

	"xerm/internal/session"
)

func TestSkillToolUseCountsSkill(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "Skill", map[string]any{"skill": "impeccable"}),
		toolUse("2026-11-19T10:00:02Z", "b", "Skill", map[string]any{"skill": "impeccable"}))
	if s.Method.Skills["impeccable"] != 2 {
		t.Fatalf("skills = %v", s.Method.Skills)
	}
}

func TestMCPToolUseGroupedByServer(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "mcp__figma__get_design_context", map[string]any{}),
		toolUse("2026-11-19T10:00:02Z", "b", "mcp__figma__get_design_context", map[string]any{}),
		toolUse("2026-11-19T10:00:03Z", "c", "mcp__claude-in-chrome__navigate", map[string]any{}))
	if s.Method.MCP["figma"]["get_design_context"] != 2 || s.Method.MCP["claude-in-chrome"]["navigate"] != 1 {
		t.Fatalf("mcp = %v", s.Method.MCP)
	}
}

func TestTaskToolUseCountsSubAgent(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "Task", map[string]any{"subagent_type": "Explore", "description": "find it"}),
		toolUse("2026-11-19T10:00:02Z", "b", "Agent", map[string]any{"description": "no type given"}))
	if s.Method.SubAgents["Explore"] != 1 || s.Method.SubAgents["general"] != 1 {
		t.Fatalf("subagents = %v", s.Method.SubAgents)
	}
}

func TestPermissionModeRecordSetsMode(t *testing.T) {
	var s session.Session
	apply(t, &s, map[string]any{"type": "permission-mode", "permissionMode": "default"},
		map[string]any{"type": "permission-mode", "permissionMode": "auto"})
	if s.Method.Mode != "auto" {
		t.Fatalf("mode = %q (last value must win)", s.Method.Mode)
	}
}

func TestHookAttachmentCounted(t *testing.T) {
	var s session.Session
	hook := map[string]any{"type": "attachment", "attachment": map[string]any{"type": "hook_success", "hookName": "PreToolUse:Bash"}}
	apply(t, &s, hook, hook, map[string]any{"type": "attachment", "attachment": map[string]any{"type": "hook_success", "hookName": "PostToolUse:Write"}})
	if s.Method.Hooks["PreToolUse:Bash"] != 2 || s.Method.Hooks["PostToolUse:Write"] != 1 {
		t.Fatalf("hooks = %v", s.Method.Hooks)
	}
}

func TestAttachmentWithoutHookNameIgnored(t *testing.T) {
	var s session.Session
	apply(t, &s, map[string]any{"type": "attachment", "attachment": map[string]any{"type": "file"}})
	if len(s.Method.Hooks) != 0 {
		t.Fatalf("hooks = %v", s.Method.Hooks)
	}
}

func TestUsageSetsContextTokensAndModel(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"), map[string]any{"type": "assistant", "timestamp": "2026-11-19T10:00:05Z",
		"message": map[string]any{"model": "claude-sonnet-5-5", "stop_reason": "end_turn",
			"usage":   map[string]any{"input_tokens": 100, "cache_read_input_tokens": 9000, "cache_creation_input_tokens": 400, "output_tokens": 50},
			"content": []any{map[string]any{"type": "text", "text": "hi"}}}})
	if s.Method.ContextTokens != 9500 || s.Method.Model != "claude-sonnet-5-5" {
		t.Fatalf("context=%d model=%q", s.Method.ContextTokens, s.Method.Model)
	}
}

func TestSyntheticModelIgnored(t *testing.T) {
	var s session.Session
	apply(t, &s, map[string]any{"type": "assistant", "timestamp": "2026-11-19T10:00:05Z",
		"message": map[string]any{"model": "<synthetic>", "content": []any{map[string]any{"type": "text", "text": "limit"}}}})
	if s.Method.Model != "" {
		t.Fatalf("model = %q", s.Method.Model)
	}
}

func TestEditAndWriteCollectFilesUniquely(t *testing.T) {
	var s session.Session
	apply(t, &s, user("2026-11-19T10:00:00Z", "go"),
		toolUse("2026-11-19T10:00:01Z", "a", "Edit", map[string]any{"file_path": "/p/a.go"}),
		toolUse("2026-11-19T10:00:02Z", "b", "Write", map[string]any{"file_path": "/p/b.go"}),
		toolUse("2026-11-19T10:00:03Z", "c", "Edit", map[string]any{"file_path": "/p/a.go"}),
		toolUse("2026-11-19T10:00:04Z", "d", "Read", map[string]any{"file_path": "/p/c.go"}))
	if len(s.Files) != 2 || s.Files[0] != "/p/a.go" || s.Files[1] != "/p/b.go" {
		t.Fatalf("files = %v", s.Files)
	}
}
