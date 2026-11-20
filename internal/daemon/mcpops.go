package daemon

import (
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"sync"
	"time"

	"xerm/internal/mcp"
)

// mcpBoard collects what xerm's MCP servers report: every tool call, per tool and per client.
type mcpBoard struct {
	mu      sync.Mutex
	recent  []mcpCall
	tools   map[string]*toolStat
	clients map[string]*clientStat
}

type mcpCall struct {
	TS      int64  `json:"ts"`
	Tool    string `json:"tool"`
	OK      bool   `json:"ok"`
	MS      int64  `json:"ms"`
	Err     string `json:"err,omitempty"`
	Agent   string `json:"agent"`
	Project string `json:"project"`
}

type toolStat struct {
	Calls, Errors int
	TotalMS       int64
	LastTS        int64
	LastErr       string
	LastErrTS     int64
}

type clientStat struct {
	Agent, Project string
	Calls          int
	LastTS         int64
}

const mcpRecent = 200

func (d *Daemon) mcpLog(raw json.RawMessage) (any, error) {
	var c mcpCall
	if err := json.Unmarshal(raw, &c); err != nil || c.Tool == "" || len(c.Tool) > 60 {
		return nil, errors.New("bad arguments")
	}
	c.TS = time.Now().Unix()
	if c.Agent == "" {
		c.Agent = "unknown"
	}
	if len(c.Err) > 200 {
		c.Err = c.Err[:200]
	}
	b := &d.mcp
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.tools == nil {
		b.tools, b.clients = map[string]*toolStat{}, map[string]*clientStat{}
	}
	b.recent = append(b.recent, c)
	if len(b.recent) > mcpRecent {
		b.recent = b.recent[len(b.recent)-mcpRecent:]
	}
	st := b.tools[c.Tool]
	if st == nil {
		st = &toolStat{}
		b.tools[c.Tool] = st
	}
	st.Calls++
	st.TotalMS += c.MS
	st.LastTS = c.TS
	if !c.OK {
		st.Errors++
		st.LastErr, st.LastErrTS = c.Err, c.TS
	}
	key := c.Agent + "|" + c.Project
	cl := b.clients[key]
	if cl == nil {
		if len(b.clients) > 100 {
			b.clients = map[string]*clientStat{}
		}
		cl = &clientStat{Agent: c.Agent, Project: c.Project}
		b.clients[key] = cl
	}
	cl.Calls++
	cl.LastTS = c.TS
	return map[string]bool{"ok": true}, nil
}

// mcpStatus is everything the MCP board shows, and a list of things that are not the way they should be.
func (d *Daemon) mcpStatus() (any, error) {
	now := time.Now().Unix()
	b := &d.mcp
	b.mu.Lock()
	defer b.mu.Unlock()
	type toolRow struct {
		Name        string `json:"name"`
		Description string `json:"description"`
		Calls       int    `json:"calls"`
		Errors      int    `json:"errors"`
		AvgMS       int64  `json:"avg_ms"`
		LastTS      int64  `json:"last_ts"`
		LastErr     string `json:"last_err,omitempty"`
	}
	var tools []toolRow
	var problems []string
	known := map[string]bool{}
	for _, c := range mcp.Catalog() {
		known[c.Name] = true
		r := toolRow{Name: c.Name, Description: c.Description}
		if st := b.tools[c.Name]; st != nil {
			r.Calls, r.Errors, r.LastTS, r.LastErr = st.Calls, st.Errors, st.LastTS, st.LastErr
			if st.Calls > 0 {
				r.AvgMS = st.TotalMS / int64(st.Calls)
			}
			if st.Calls >= 3 && st.Errors*100/st.Calls >= 30 {
				problems = append(problems, fmt.Sprintf("%s fails %d of %d calls (last: %s)", c.Name, st.Errors, st.Calls, st.LastErr))
			} else if st.LastErrTS > 0 && now-st.LastErrTS < 600 {
				problems = append(problems, fmt.Sprintf("%s failed %d min ago: %s", c.Name, (now-st.LastErrTS)/60, st.LastErr))
			}
			if r.AvgMS > 1500 {
				problems = append(problems, fmt.Sprintf("%s is slow: %d ms on average", c.Name, r.AvgMS))
			}
		}
		tools = append(tools, r)
	}
	for name := range b.tools {
		if !known[name] {
			problems = append(problems, "a tool xerm does not offer was called: "+name)
		}
	}
	var clients []clientStat
	for _, c := range b.clients {
		clients = append(clients, *c)
	}
	sort.Slice(clients, func(i, j int) bool { return clients[i].LastTS > clients[j].LastTS })
	recent := append([]mcpCall(nil), b.recent...)
	for i, j := 0, len(recent)-1; i < j; i, j = i+1, j-1 {
		recent[i], recent[j] = recent[j], recent[i] // newest first
	}
	if len(recent) > 60 {
		recent = recent[:60]
	}
	if len(recent) == 0 {
		problems = append(problems, "no agent has used the xerm tools since the daemon started (is xerm registered in Claude with `claude mcp add`?)")
	}
	notes, projects := 0, 0
	if d.Memory != nil {
		notes, projects = d.Memory.Count()
	}
	if problems == nil {
		problems = []string{}
	}
	return map[string]any{"tools": tools, "recent": recent, "clients": nonNil(clients), "problems": problems,
		"memory": map[string]int{"notes": notes, "projects": projects}, "since": d.started.Unix()}, nil
}
