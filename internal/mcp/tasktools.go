package mcp

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

func memoryTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	return []map[string]any{
		{"name": "recall", "description": "Search the shared memory of this project: notes that every agent (Claude Code, OpenCode, others) wrote, plus an automatic digest of each finished session. Call it at the start of work and before big decisions. Empty query returns the newest notes.", "inputSchema": schema(map[string]any{"query": str("words to look for (optional)"), "kind": str("decision, fact, todo, warning, summary or session (optional)"), "fleet": str("only this team's notes (optional)"), "limit": map[string]any{"type": "integer"}})},
		{"name": "remember", "description": "Save a short note every other agent in this project will see: a decision and why, a fact about the codebase, something left to do, a warning. Write what a colleague taking over would need. One idea per note, under 400 characters. Do not store secrets.", "inputSchema": schema(map[string]any{"text": str("the note"), "kind": str("decision | fact | todo | warning | summary"), "tags": map[string]any{"type": "array", "items": map[string]any{"type": "string"}}, "everywhere": map[string]any{"type": "boolean", "description": "true = applies to every project, not only this one"}, "fleet": str("team name, if you work as part of a fleet (optional)")}, "text", "kind")},
	}
}

func (s *Server) memoryTool(name string, raw json.RawMessage) (string, error) {
	var a struct {
		Query      string   `json:"query"`
		Kind       string   `json:"kind"`
		Fleet      string   `json:"fleet"`
		Limit      int      `json:"limit"`
		Text       string   `json:"text"`
		Tags       []string `json:"tags"`
		Everywhere bool     `json:"everywhere"`
	}
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &a)
	}
	abs, _ := filepath.Abs(s.Root)
	if name == "remember" {
		project := abs
		if a.Everywhere {
			project = ""
		}
		agent := os.Getenv("XERM_AGENT")
		if agent == "" {
			agent = "agent"
		}
		if _, err := s.Call("memory.add", map[string]any{"agent": agent, "sid": os.Getenv("XERM_SESSION"), "project": project, "kind": a.Kind, "text": a.Text, "tags": a.Tags, "fleet": a.Fleet}); err != nil {
			return "", err
		}
		return "saved", nil
	}
	var kinds []string
	if a.Kind != "" {
		kinds = []string{a.Kind}
	}
	res, err := s.Call("memory.recall", map[string]any{"project": abs, "text": a.Query, "kinds": kinds, "fleet": a.Fleet, "limit": a.Limit})
	if err != nil {
		return "", err
	}
	var r struct {
		Notes []struct {
			Agent, Kind, Text, Fleet string
			TS                       int64
			Tags                     []string
		} `json:"notes"`
	}
	if json.Unmarshal(res, &r) != nil {
		return "", errors.New("unexpected reply from xerm")
	}
	if len(r.Notes) == 0 {
		return "no notes yet", nil
	}
	var b strings.Builder
	for _, n := range r.Notes {
		fmt.Fprintf(&b, "[%s · %s · %s] %s\n", n.Kind, n.Agent, agoText(int(time.Now().Unix()-n.TS)), n.Text)
	}
	return b.String(), nil
}

func historyTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	return []map[string]any{
		{"name": "project_history", "description": "List the recent conversations that ANY coding agent (Claude Code, OpenCode, ...) had in this project: who, what was asked, how it ended. Call this when you start work or when your user says 'continue', so you know what was already done and by whom.", "inputSchema": schema(map[string]any{"days": map[string]any{"type": "integer", "description": "how far back; 0 or omitted = all time"}, "query": str("words that must appear in the title, the question or the ending"), "agent": str("only this agent: claude, opencode, gemini, codex or agy"), "all_projects": map[string]any{"type": "boolean", "description": "search every project on the machine, not only this one"}, "limit": map[string]any{"type": "integer"}})},
		{"name": "read_conversation", "description": "Read the last messages of one conversation listed by project_history (any agent). Use it to pick up exactly where another agent stopped.", "inputSchema": schema(map[string]any{"session_id": str("id from project_history"), "limit": map[string]any{"type": "integer", "description": "number of recent messages (default 12, max 40)"}}, "session_id")},
	}
}

func (s *Server) historyTool(name string, raw json.RawMessage) (string, error) {
	var a struct {
		Days     int    `json:"days"`
		SID      string `json:"session_id"`
		Limit    int    `json:"limit"`
		Query    string `json:"query"`
		Agent    string `json:"agent"`
		AllProjs bool   `json:"all_projects"`
	}
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &a)
	}
	if name == "project_history" {
		abs, _ := filepath.Abs(s.Root)
		if a.AllProjs {
			abs = ""
		}
		res, err := s.Call("history.list", map[string]any{"cwd": abs, "days": a.Days, "query": a.Query, "agent": a.Agent, "limit": a.Limit})
		if err != nil {
			return "", err
		}
		var r struct {
			Sessions []struct {
				SID, Agent, CWD, Title, Asked, Last, Status string
				Age                                         int
				Live                                        bool
			} `json:"sessions"`
		}
		if json.Unmarshal(res, &r) != nil {
			return "", errors.New("unexpected reply from xerm")
		}
		if len(r.Sessions) == 0 {
			return "no earlier conversations in this project", nil
		}
		var b strings.Builder
		for _, x := range r.Sessions {
			live := ""
			if x.Live {
				live = " (running now)"
			}
			where := ""
			if a.AllProjs && x.CWD != "" {
				where = "  in " + x.CWD
			}
			fmt.Fprintf(&b, "%s  [%s, %s]  %s ago%s%s\n  title: %s\n  asked: %s\n  last:  %s\n", x.SID, x.Agent, x.Status, ago(x.Age), live, where, x.Title, oneLine(x.Asked), oneLine(x.Last))
		}
		return b.String(), nil
	}
	if a.SID == "" {
		return "", errors.New("session_id is required")
	}
	res, err := s.Call("history.get", map[string]any{"sid": a.SID, "limit": a.Limit})
	if err != nil {
		return "", err
	}
	var r struct {
		Turns []struct{ Role, Text string } `json:"turns"`
	}
	if json.Unmarshal(res, &r) != nil {
		return "", errors.New("unexpected reply from xerm")
	}
	var b strings.Builder
	for _, t := range r.Turns {
		who := "USER"
		if t.Role == "assistant" {
			who = "AGENT"
		}
		fmt.Fprintf(&b, "[%s]\n%s\n\n", who, t.Text)
	}
	if b.Len() == 0 {
		return "that conversation has no messages", nil
	}
	return b.String(), nil
}

func ago(sec int) string {
	switch {
	case sec >= 86400:
		return fmt.Sprintf("%dd", sec/86400)
	case sec >= 3600:
		return fmt.Sprintf("%dh", sec/3600)
	case sec >= 60:
		return fmt.Sprintf("%dm", sec/60)
	}
	return "just now"
}

func agoText(sec int) string {
	if a := ago(sec); a != "just now" {
		return a + " ago"
	}
	return "just now"
}

func oneLine(s string) string { return strings.Join(strings.Fields(s), " ") }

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
