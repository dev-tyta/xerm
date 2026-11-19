// Package dropin reads status files that any agent or wrapper can write to
// ~/.agent-tracker/*.json, so non-Claude agents can appear on the board.
package dropin

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"xerm/internal/session"
)

var safeID = regexp.MustCompile(`^[A-Za-z0-9._-]{1,80}$`)

// Slots is the number of 10-minute activity slots in a View (12 hours).
const Slots = 72

type file struct {
	Agent     string  `json:"agent"`
	ID        string  `json:"id"`
	CWD       string  `json:"cwd"`
	Branch    string  `json:"branch"`
	Status    string  `json:"status"`
	Title     string  `json:"title"`
	Prompt    string  `json:"prompt"`
	Text      string  `json:"text"`
	Now       string  `json:"now"`
	Resume    string  `json:"resume"`
	Updated   float64 `json:"updated"`
	ToolCalls int     `json:"tool_calls"`
	Tasks     []struct {
		Subject string `json:"subject"`
		Status  string `json:"status"`
	} `json:"tasks"`
}

// Read returns a View for every fresh, valid drop-in file in dir.
func Read(dir string, now time.Time, hours float64) []session.View {
	nowF := float64(now.Unix())
	cutoff := nowF - hours*3600
	paths, _ := filepath.Glob(filepath.Join(dir, "*.json"))
	var out []session.View
	for _, p := range paths {
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var f file
		if json.Unmarshal(b, &f) != nil || f.CWD == "" {
			continue
		}
		ts := f.Updated
		if ts == 0 {
			fi, err := os.Stat(p)
			if err != nil {
				continue
			}
			ts = float64(fi.ModTime().Unix())
		}
		if ts < cutoff {
			continue
		}
		status := session.Status(f.Status)
		switch status {
		case session.Working, session.Waiting, session.Done, session.Idle:
		default:
			status = session.Idle
		}
		if status == session.Working && nowF-ts > session.ThinkAfter {
			status = session.Waiting
		}
		agent := f.Agent
		if agent == "" {
			agent = "agent"
		}
		sid := f.ID
		if !safeID.MatchString(sid) { // untrusted: ids become file names elsewhere
			sid = strings.TrimSuffix(filepath.Base(p), ".json")
		}
		v := session.View{
			SID: sid, Agent: agent, CWD: f.CWD, Branch: f.Branch, Title: f.Title, Prompt: f.Prompt, Text: f.Text,
			Project: filepath.Base(strings.TrimRight(f.CWD, "/")), Status: status,
			ToolCalls: f.ToolCalls, FirstTS: int64(ts), LastTS: int64(ts),
			Activity: make([]int, Slots), ResumeCmd: f.Resume, Tasks: []session.Task{}, Files: []string{},
		}
		if age := nowF - ts; age > 0 {
			v.AgeSec = int(age)
		}
		if f.Now != "" {
			v.Now = &session.Pending{Summary: f.Now, TS: ts}
		}
		for _, t := range f.Tasks {
			st := t.Status
			if st == "" {
				st = "pending"
			}
			v.Tasks = append(v.Tasks, session.Task{Subject: t.Subject, Status: st})
		}
		out = append(out, v)
	}
	return out
}
