package mcp

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

func taskTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	return []map[string]any{
		{"name": "list_tasks", "description": "List the work your user queued in xerm (draft, queued and running tasks). Use project to see only the tasks for one folder.", "inputSchema": schema(map[string]any{"project": str("absolute project folder; omit for all")})},
		{"name": "claim_task", "description": "Take over a queued task yourself instead of letting xerm start a new agent for it. Works only when your user allows xerm to start queued tasks on its own; otherwise ask them to approve it in xerm.", "inputSchema": schema(map[string]any{"id": str("task id from list_tasks"), "session_id": str("your own session id, if you know it")}, "id")},
		{"name": "report_progress", "description": "Tell your user how a task you claimed is going (one short line). Set done to true when the task is finished.", "inputSchema": schema(map[string]any{"id": str("task id"), "note": str("one-line progress note"), "done": map[string]any{"type": "boolean"}, "session_id": str("your own session id, if you know it")}, "id", "note")},
	}
}

func (s *Server) taskTool(name string, raw json.RawMessage) (string, error) {
	if s.Call == nil {
		return "", errors.New("xerm tasks are not available here")
	}
	var a struct {
		ID      string `json:"id"`
		SID     string `json:"session_id"`
		Note    string `json:"note"`
		Done    bool   `json:"done"`
		Project string `json:"project"`
	}
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &a)
	}
	switch name {
	case "list_tasks":
		res, err := s.Call("task.list", nil)
		if err != nil {
			return "", err
		}
		var r struct {
			Tasks []struct {
				ID, Title, Project, State, Progress string
				DoneWhen                            string `json:"done_when"`
			} `json:"tasks"`
		}
		if json.Unmarshal(res, &r) != nil {
			return "", errors.New("unexpected reply from xerm")
		}
		var b strings.Builder
		for _, t := range r.Tasks {
			if (t.State != "draft" && t.State != "queued" && t.State != "running") || (a.Project != "" && t.Project != a.Project) {
				continue
			}
			fmt.Fprintf(&b, "%s  [%s]  %s  (%s)\n", t.ID, t.State, t.Title, t.Project)
			if t.DoneWhen != "" {
				fmt.Fprintf(&b, "    done when: %s\n", t.DoneWhen)
			}
			if t.Progress != "" {
				fmt.Fprintf(&b, "    progress: %s\n", t.Progress)
			}
		}
		if b.Len() == 0 {
			return "no open tasks", nil
		}
		return b.String(), nil
	case "claim_task":
		if a.ID == "" {
			return "", errors.New("id is required")
		}
		res, err := s.Call("task.claim", map[string]string{"id": a.ID, "session_id": a.SID})
		if err != nil {
			return "", err
		}
		var t struct{ Title, Prompt string }
		_ = json.Unmarshal(res, &t)
		return fmt.Sprintf("claimed: %s\n\n%s", t.Title, t.Prompt), nil
	case "report_progress":
		if a.ID == "" || strings.TrimSpace(a.Note) == "" {
			return "", errors.New("id and note are required")
		}
		if _, err := s.Call("task.progress", map[string]any{"id": a.ID, "note": a.Note, "done": a.Done, "session_id": a.SID}); err != nil {
			return "", err
		}
		return "recorded", nil
	}
	return "", errors.New("unknown tool")
}
