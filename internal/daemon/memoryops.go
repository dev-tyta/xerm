package daemon

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"xerm/internal/memory"
	"xerm/internal/session"
)

// memoryOp serves memory.add and memory.recall: the notes every agent shares.
func (d *Daemon) memoryOp(op string, raw json.RawMessage) (any, error) {
	if d.Memory == nil {
		return nil, errors.New("shared memory is not enabled")
	}
	if op == "memory.add" {
		var n memory.Note
		if err := json.Unmarshal(raw, &n); err != nil {
			return nil, errors.New("bad arguments")
		}
		n.Key = "" // keys are for xerm's own digests; an agent's note is never silently replaced
		return d.Memory.Add(n)
	}
	var q struct {
		Project string   `json:"project"`
		Text    string   `json:"text"`
		Kinds   []string `json:"kinds"`
		Fleet   string   `json:"fleet"`
		Limit   int      `json:"limit"`
	}
	if err := json.Unmarshal(raw, &q); err != nil {
		return nil, errors.New("bad arguments")
	}
	notes := d.Memory.Recall(memory.Query{Project: q.Project, Text: q.Text, Kinds: q.Kinds, Fleet: q.Fleet, Limit: q.Limit})
	if notes == nil {
		notes = []memory.Note{}
	}
	return map[string]any{"notes": notes}, nil
}

// digestTick writes a short memory note about a session when it finishes a piece of work, so the next agent in
// the project learns what happened even if nobody wrote a note by hand. One note per session, kept up to date.
func (d *Daemon) digestTick(views []session.View) {
	if d.Memory == nil {
		return
	}
	if d.digestPrev == nil {
		d.digestPrev = map[string]session.Status{}
	}
	for _, v := range views {
		prev, known := d.digestPrev[v.SID]
		d.digestPrev[v.SID] = v.Status
		if !known || prev != session.Working || v.Status != session.Done || (v.Agent != "claude" && v.Agent != "opencode") || v.CWD == "" || v.CWD[0] != '/' {
			continue
		}
		text := fmt.Sprintf("Asked: %s | Result: %s", clip(oneLine(v.Prompt), 300), clip(oneLine(v.Text), 500))
		if n := len(v.Files); n > 0 {
			shown := v.Files
			if n > 5 {
				shown = v.Files[:5]
			}
			text += fmt.Sprintf(" | Files (%d): %s", n, strings.Join(shown, ", "))
		}
		_, _ = d.Memory.Add(memory.Note{Agent: v.Agent, SID: v.SID, Project: v.CWD, Kind: "session", Key: "digest:" + v.SID, Text: text, Tags: []string{"digest"}})
	}
}

func oneLine(s string) string { return strings.Join(strings.Fields(s), " ") }
