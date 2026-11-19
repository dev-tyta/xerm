// Package transcript turns Claude Code JSONL session records into session state.
package transcript

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"time"

	"xerm/internal/session"
)

type block struct {
	Type      string          `json:"type"`
	Text      string          `json:"text"`
	ID        string          `json:"id"`
	Name      string          `json:"name"`
	Input     json.RawMessage `json:"input"`
	ToolUseID string          `json:"tool_use_id"`
}

type message struct {
	Content    json.RawMessage `json:"content"`
	StopReason string          `json:"stop_reason"`
}

type record struct {
	Type        string  `json:"type"`
	Timestamp   string  `json:"timestamp"`
	CWD         string  `json:"cwd"`
	GitBranch   string  `json:"gitBranch"`
	IsSidechain bool    `json:"isSidechain"`
	IsMeta      bool    `json:"isMeta"`
	AITitle     string  `json:"aiTitle"`
	Message     message `json:"message"`
}

// parseTS mirrors the reference: first 19 characters, UTC, no fractions.
func parseTS(s string) float64 {
	if len(s) < 19 {
		return 0
	}
	t, err := time.Parse("2006-01-02T15:04:05", s[:19])
	if err != nil {
		return 0
	}
	return float64(t.Unix())
}

// trunc cuts to n runes.
func trunc(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n])
}

func blocks(raw json.RawMessage) (text string, bs []block) {
	if len(raw) == 0 {
		return "", nil
	}
	if raw[0] == '"' {
		_ = json.Unmarshal(raw, &text)
		return text, nil
	}
	_ = json.Unmarshal(raw, &bs)
	var parts []string
	for _, b := range bs {
		if b.Type == "text" {
			parts = append(parts, b.Text)
		}
	}
	return strings.Join(parts, " "), bs
}

func inputMap(raw json.RawMessage) map[string]any {
	var m map[string]any
	_ = json.Unmarshal(raw, &m)
	return m
}

func str(m map[string]any, k string) string {
	if v, ok := m[k].(string); ok {
		return v
	}
	return ""
}

func toolSummary(name string, in map[string]any) string {
	switch name {
	case "Bash":
		return "Bash: " + trunc(strings.ReplaceAll(str(in, "command"), "\n", " "), 70)
	case "Edit", "Write", "MultiEdit", "Read", "NotebookEdit":
		p := str(in, "file_path")
		if p == "" {
			p = str(in, "notebook_path")
		}
		return name + " " + filepath.Base(p)
	case "Task", "Agent":
		return "Agent: " + trunc(str(in, "description"), 60)
	case "Grep", "Glob":
		return name + " " + trunc(str(in, "pattern"), 40)
	}
	if strings.HasPrefix(name, "mcp__") {
		i := strings.LastIndex(name, "__")
		return name[i+2:]
	}
	return name
}

func taskEvent(s *session.Session, name string, in map[string]any) {
	if s.TaskIDs == nil {
		s.TaskIDs = map[string]int{}
	}
	switch name {
	case "TaskCreate":
		s.NextTaskID++
		subj := str(in, "subject")
		if subj == "" {
			subj = str(in, "description")
		}
		if subj == "" {
			subj = "task"
		}
		s.TaskIDs[itoa(s.NextTaskID)] = len(s.Tasks)
		s.Tasks = append(s.Tasks, session.Task{Subject: subj, Status: "pending"})
	case "TaskUpdate":
		id := ""
		switch v := in["taskId"].(type) {
		case string:
			id = v
		case float64:
			id = itoa(int(v))
		}
		idx, ok := s.TaskIDs[id]
		if !ok {
			idx = len(s.Tasks)
			s.TaskIDs[id] = idx
			s.Tasks = append(s.Tasks, session.Task{Subject: "task " + id, Status: "pending"})
		}
		if st := str(in, "status"); st == "deleted" {
			removeTask(s, id, idx)
			return
		} else if st != "" {
			s.Tasks[idx].Status = st
		}
		if sub := str(in, "subject"); sub != "" {
			s.Tasks[idx].Subject = sub
		}
	case "TodoWrite":
		s.Tasks, s.TaskIDs, s.NextTaskID = nil, map[string]int{}, 0
		todos, _ := in["todos"].([]any)
		for i, t := range todos {
			tm, _ := t.(map[string]any)
			subj, st := str(tm, "content"), str(tm, "status")
			if subj == "" {
				subj = "task"
			}
			if st == "" {
				st = "pending"
			}
			s.Tasks = append(s.Tasks, session.Task{Subject: subj, Status: st})
			s.TaskIDs[itoa(i+1)] = i
		}
		s.NextTaskID = len(s.Tasks)
	}
}

// removeTask drops a deleted plan task and re-indexes the ids that follow it.
func removeTask(s *session.Session, id string, idx int) {
	s.Tasks = append(s.Tasks[:idx], s.Tasks[idx+1:]...)
	delete(s.TaskIDs, id)
	for k, v := range s.TaskIDs {
		if v > idx {
			s.TaskIDs[k] = v - 1
		}
	}
}

func itoa(n int) string {
	b, _ := json.Marshal(n)
	return string(b)
}

// Apply applies one JSONL record to the session.
func Apply(s *session.Session, line []byte) error {
	var r record
	if err := json.Unmarshal(line, &r); err != nil {
		return err
	}
	if r.Type == "ai-title" {
		if r.AITitle != "" {
			s.Title = r.AITitle
		}
		return nil
	}
	if (r.Type != "user" && r.Type != "assistant") || r.IsSidechain {
		return nil
	}
	ts := parseTS(r.Timestamp)
	if ts > 0 {
		if ts > s.LastTS {
			s.LastTS = ts
		}
		if s.FirstTS == 0 {
			s.FirstTS = ts
		}
	}
	if r.CWD != "" && s.CWD == "" {
		s.CWD = r.CWD
	}
	if r.GitBranch != "" && r.GitBranch != "HEAD" {
		s.Branch = r.GitBranch
	}
	text, bs := blocks(r.Message.Content)

	if r.Type == "user" {
		hasResult := false
		for _, b := range bs {
			if b.Type != "tool_result" {
				continue
			}
			hasResult = true
			if s.Pending != nil && b.ToolUseID == s.Pending.ID {
				s.Pending = nil
			}
		}
		text = strings.TrimSpace(text)
		if text != "" && !r.IsMeta && !strings.HasPrefix(text, "<") && !hasResult {
			s.Prompt, s.Turn, s.Pending = text, "working", nil
		}
		return nil
	}

	at := ts
	if at == 0 {
		at = s.LastTS
	}
	for _, b := range bs {
		switch b.Type {
		case "text":
			if t := strings.TrimSpace(b.Text); t != "" {
				s.Text = t
			}
		case "tool_use":
			in := inputMap(b.Input)
			s.ToolCalls++
			if s.Buckets == nil {
				s.Buckets = map[int64]int{}
			}
			s.Buckets[int64(at)/600]++
			taskEvent(s, b.Name, in)
			s.Pending = &session.Pending{ID: b.ID, TS: at, Summary: toolSummary(b.Name, in)}
		}
	}
	switch r.Message.StopReason {
	case "end_turn", "stop_sequence", "max_tokens":
		s.Turn, s.Pending = "done", nil
	case "tool_use":
		s.Turn = "working"
	default:
		if s.Pending != nil {
			s.Turn = "working"
		}
	}
	return nil
}
