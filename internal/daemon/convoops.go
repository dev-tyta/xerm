package daemon

import (
	"encoding/json"
	"errors"
	"regexp"
	"runtime/debug"
	"time"

	"xerm/internal/convo"
	"xerm/internal/session"
)

var sidRe = regexp.MustCompile(`^[A-Za-z0-9._-]{1,80}$`)

// indexTick refreshes the search index in the background at most every 30 seconds.
func (d *Daemon) indexTick(now time.Time, views []session.View) {
	if d.Index == nil || now.Unix()%60 > 3 || !d.indexBusy.CompareAndSwap(false, true) {
		return
	}
	var srcs []convo.Source
	for _, v := range views {
		if v.CWD == "" {
			continue
		}
		path, _, ok := d.Store.TranscriptPath(v.SID)
		if !ok {
			continue
		}
		srcs = append(srcs, convo.Source{SID: v.SID, Project: v.Project, Path: path, Size: sizeOf(path), MTime: mtimeOf(path)})
	}
	go func() { defer debug.FreeOSMemory(); defer d.indexBusy.Store(false); d.Index.Refresh(srcs) }()
}

func (d *Daemon) convoOp(op string, raw json.RawMessage) (any, error) {
	var a struct {
		SID    string `json:"sid"`
		Before int64  `json:"before"`
		Limit  int    `json:"limit"`
		Q      string `json:"q"`
	}
	if len(raw) > 0 {
		if err := json.Unmarshal(raw, &a); err != nil {
			return nil, errors.New("bad arguments")
		}
	}
	switch op {
	case "convo.get":
		if !sidRe.MatchString(a.SID) {
			return nil, errors.New("invalid session id")
		}
		path, _, ok := d.Store.TranscriptPath(a.SID)
		if !ok {
			return nil, errors.New("conversation not found")
		}
		if a.Limit <= 0 || a.Limit > 200 {
			a.Limit = 40
		}
		return convo.Load(path, a.Limit, a.Before)
	case "convo.search":
		if d.Index == nil {
			return []convo.Hit{}, nil
		}
		if len(a.Q) > 200 {
			a.Q = a.Q[:200]
		}
		hits := d.Index.Search(a.Q, 50)
		if hits == nil {
			hits = []convo.Hit{}
		}
		return hits, nil
	}
	return nil, errors.New("unknown op")
}

func sizeOf(p string) int64 {
	if fi, err := osStat(p); err == nil {
		return fi.Size()
	}
	return 0
}

func mtimeOf(p string) int64 {
	if fi, err := osStat(p); err == nil {
		return fi.ModTime().Unix()
	}
	return 0
}
