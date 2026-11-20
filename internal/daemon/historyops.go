package daemon

import (
	"encoding/json"
	"errors"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"xerm/internal/convo"
	"xerm/internal/opencode"
	"xerm/internal/session"
)

// historyOp serves history.list and history.get: the conversations of every agent (Claude and OpenCode) that
// worked in a project folder, so any agent can read what the others did there.
func (d *Daemon) historyOp(op string, raw json.RawMessage) (any, error) {
	var a struct {
		CWD   string `json:"cwd"`
		Days  int    `json:"days"`
		SID   string `json:"sid"`
		Limit int    `json:"limit"`
	}
	if err := json.Unmarshal(raw, &a); err != nil {
		return nil, errors.New("bad arguments")
	}
	if op == "history.get" {
		return d.historyGet(a.SID, a.Limit)
	}
	if !filepath.IsAbs(a.CWD) {
		return nil, errors.New("cwd must be an absolute project folder")
	}
	days := a.Days
	if days <= 0 || days > 14 {
		days = 3
	}
	hours := float64(days * 24)
	now := time.Now()
	all := d.Store.Scan(now, hours)
	if d.OpenCode != nil {
		oc := &opencode.Reader{DB: d.OpenCode.DB, Hours: hours} // a private reader with a wider window; the daemon's own keeps its cache
		all = append(all, oc.Views(now)...)
	}
	var list []map[string]any
	for _, v := range all {
		if !inProject(v.CWD, a.CWD) {
			continue
		}
		list = append(list, map[string]any{"sid": v.SID, "agent": v.Agent, "title": clip(v.Title, 100), "asked": clip(v.Prompt, 400),
			"last": clip(v.Text, 400), "age": v.AgeSec, "files": len(v.Files), "live": v.Live, "status": v.Status})
	}
	sort.SliceStable(list, func(i, j int) bool { return list[i]["age"].(int) < list[j]["age"].(int) })
	if len(list) > 30 {
		list = list[:30]
	}
	if list == nil {
		list = []map[string]any{}
	}
	return map[string]any{"sessions": list}, nil
}

// inProject is true when the session's folder is the project folder, inside it, or a parent of it.
func inProject(sessionCWD, project string) bool {
	s, p := filepath.Clean(sessionCWD), filepath.Clean(project)
	return s == p || strings.HasPrefix(s, p+"/") || strings.HasPrefix(p, s+"/")
}

func (d *Daemon) historyGet(sid string, limit int) (any, error) {
	if sid == "" {
		return nil, errors.New("sid is required")
	}
	if limit <= 0 || limit > 40 {
		limit = 12
	}
	var turns []map[string]any
	if strings.HasPrefix(sid, "ses_") && d.OpenCode != nil { // OpenCode session ids
		ts, err := d.OpenCode.Thread(sid, limit)
		if err != nil {
			return nil, errors.New("could not read that OpenCode session")
		}
		for _, t := range ts {
			turns = append(turns, map[string]any{"role": t.Role, "text": clip(t.Text, 2500)})
		}
	} else if sidOK.MatchString(sid) {
		p, _, ok := d.Store.TranscriptPath(sid)
		if !ok {
			return nil, errors.New("no conversation with that id")
		}
		th, err := convo.LoadCap(p, limit, 0, 4<<20)
		if err != nil {
			return nil, err
		}
		for _, t := range th.Turns {
			turns = append(turns, map[string]any{"role": t.Role, "text": clip(t.Text, 2500)})
		}
	} else {
		return nil, errors.New("not a conversation id")
	}
	if turns == nil {
		turns = []map[string]any{}
	}
	return map[string]any{"sid": sid, "turns": turns}, nil
}

var _ = session.View{}
