package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"xerm/internal/convo"
	"xerm/internal/histindex"
	"xerm/internal/session"
)

// historyOp serves history.list, history.get and history.reindex: the conversations of every agent on the
// machine (Claude in any account, Gemini, Codex, Antigravity, OpenCode), searchable by project, words, agent and age.
func (d *Daemon) historyOp(op string, raw json.RawMessage) (any, error) {
	var a struct {
		CWD   string `json:"cwd"`
		Days  int    `json:"days"`
		Text  string `json:"query"`
		Agent string `json:"agent"`
		SID   string `json:"sid"`
		Limit int    `json:"limit"`
	}
	if err := json.Unmarshal(raw, &a); err != nil {
		return nil, errors.New("bad arguments")
	}
	switch op {
	case "history.get":
		return d.historyGet(a.SID, a.Limit)
	case "history.reindex":
		if d.History == nil {
			return nil, errors.New("history is not enabled")
		}
		return map[string]int{"conversations": d.History.Refresh(d.historySources())}, nil
	}
	if a.CWD != "" && !filepath.IsAbs(a.CWD) {
		return nil, errors.New("cwd must be an absolute project folder")
	}
	if a.Days < 0 || a.Days > 3650 {
		a.Days = 0
	}
	now := time.Now()
	live := map[string]session.View{}
	for _, v := range d.views() {
		live[v.SID] = v
	}
	var found []histindex.Entry
	if d.History != nil {
		found = histindex.Find(d.History.All(), histindex.Filter{CWD: a.CWD, Text: a.Text, Agent: a.Agent, Days: a.Days, Limit: a.Limit}, now)
	}
	have := map[string]bool{}
	list := []map[string]any{}
	add := func(e histindex.Entry) {
		have[e.SID] = true
		m := map[string]any{"sid": e.SID, "agent": e.Agent, "cwd": e.CWD, "title": clip(e.Title, 100), "asked": clip(e.Asked, 400), "last": clip(e.Last, 400),
			"age": int(now.Unix() - e.LastTS), "status": "done"}
		if v, ok := live[e.SID]; ok { // what the board knows is fresher than the saved list
			m["status"], m["live"], m["age"] = v.Status, v.Live, v.AgeSec
			if v.Text != "" {
				m["last"] = clip(v.Text, 400)
			}
		}
		list = append(list, m)
	}
	for _, e := range found {
		add(e)
	}
	for _, v := range live { // sessions younger than the last index run
		if have[v.SID] || (a.CWD != "" && !inProject(v.CWD, a.CWD)) || (a.Agent != "" && v.Agent != a.Agent) {
			continue
		}
		if a.Text != "" && !strings.Contains(strings.ToLower(v.Title+" "+v.Prompt+" "+v.Text), strings.ToLower(a.Text)) {
			continue
		}
		list = append(list, map[string]any{"sid": v.SID, "agent": v.Agent, "cwd": v.CWD, "title": clip(v.Title, 100), "asked": clip(v.Prompt, 400), "last": clip(v.Text, 400),
			"age": v.AgeSec, "status": v.Status, "live": v.Live})
	}
	sort.SliceStable(list, func(i, j int) bool { return list[i]["age"].(int) < list[j]["age"].(int) })
	limit := a.Limit
	if limit <= 0 || limit > 100 {
		limit = 30
	}
	if len(list) > limit {
		list = list[:limit]
	}
	return map[string]any{"sessions": list, "total_known": d.historyCount()}, nil
}

func (d *Daemon) historyCount() int {
	if d.History == nil {
		return 0
	}
	return len(d.History.All())
}

func (d *Daemon) historySources() histindex.Sources {
	home, _ := os.UserHomeDir()
	s := histindex.DefaultSources(home)
	return s
}

// inProject is true when the session's folder is the project folder, inside it, or a parent of it.
func inProject(sessionCWD, project string) bool {
	s, p := filepath.Clean(sessionCWD), filepath.Clean(project)
	return s == p || strings.HasPrefix(s, p+"/") || strings.HasPrefix(p, s+"/")
}

func (d *Daemon) historyGet(sid string, limit int) (any, error) {
	if sid == "" || len(sid) > 120 {
		return nil, errors.New("sid is required")
	}
	if limit <= 0 || limit > 40 {
		limit = 12
	}
	var turns []map[string]any
	add := func(role, text string) { turns = append(turns, map[string]any{"role": role, "text": clip(text, 2500)}) }
	var entry *histindex.Entry
	if d.History != nil {
		for _, e := range d.History.All() {
			if e.SID == sid {
				e := e
				entry = &e
				break
			}
		}
	}
	switch {
	case strings.HasPrefix(sid, "ses_") && d.OpenCode != nil: // OpenCode
		ts, err := d.OpenCode.Thread(sid, limit)
		if err != nil {
			return nil, errors.New("could not read that OpenCode session")
		}
		for _, t := range ts {
			add(t.Role, t.Text)
		}
	case sidOK.MatchString(sid) && func() bool { _, _, ok := d.Store.TranscriptPath(sid); return ok }():
		p, _, _ := d.Store.TranscriptPath(sid)
		th, err := convo.LoadCap(p, limit, 0, 4<<20)
		if err != nil {
			return nil, err
		}
		for _, t := range th.Turns {
			add(t.Role, t.Text)
		}
	case entry != nil && entry.Agent == "claude" && entry.Path != "": // another account's transcript
		th, err := convo.LoadCap(entry.Path, limit, 0, 4<<20)
		if err != nil {
			return nil, err
		}
		for _, t := range th.Turns {
			add(t.Role, t.Text)
		}
	case entry != nil && entry.Agent == "gemini" && entry.Path != "":
		for _, t := range histindex.GeminiTurns(entry.Path, limit) {
			add(t[0], t[1])
		}
	case entry != nil: // Codex and Antigravity keep no readable transcript here: the question and the ending are what is known
		if entry.Asked != "" {
			add("user", entry.Asked)
		}
		if entry.Last != "" && entry.Last != entry.Asked {
			add("assistant", "(last recorded) "+entry.Last)
		}
		if entry.Title != "" {
			add("assistant", "(title) "+entry.Title)
		}
	default:
		return nil, errors.New("no conversation with that id")
	}
	if turns == nil {
		turns = []map[string]any{}
	}
	return map[string]any{"sid": sid, "turns": turns}, nil
}

var _ = session.View{}
