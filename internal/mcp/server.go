// Package mcp is a small Model Context Protocol server (JSON-RPC 2.0 over stdio) that lets an agent ask
// questions about a project's file graph: where a symbol is defined, what a file depends on, what a change
// could affect. It answers from static analysis only and never writes anything.
package mcp

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"xerm/internal/graph"
)

// Server answers MCP requests for one project root. Call (optional) reaches the xerm daemon; with it the
// server also offers the task tools.
type Server struct {
	Root string
	Call func(op string, args any) (json.RawMessage, error)
	// NoReport stops the server telling the daemon about each tool call (tests that inspect daemon calls set it).
	NoReport bool

	mu    sync.Mutex
	g     graph.Graph
	q     *graph.Query
	built time.Time
}

type request struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      json.RawMessage `json:"id,omitempty"`
	Method  string          `json:"method"`
	Params  json.RawMessage `json:"params,omitempty"`
}

type rpcError struct {
	Code    int    `json:"code"`
	Message string `json:"message"`
}

func reply(w io.Writer, id json.RawMessage, result any, e *rpcError) {
	m := map[string]any{"jsonrpc": "2.0", "id": json.RawMessage("null")}
	if len(id) > 0 {
		m["id"] = id
	}
	if e != nil {
		m["error"] = e
	} else {
		m["result"] = result
	}
	b, _ := json.Marshal(m)
	_, _ = w.Write(append(b, '\n'))
}

// Serve reads newline-delimited JSON-RPC messages until r closes.
func (s *Server) Serve(r io.Reader, w io.Writer) error {
	br := bufio.NewReaderSize(r, 64<<10)
	for {
		line, err := readLine(br, maxRequest)
		if err != nil && line == "" {
			if err == io.EOF {
				return nil
			}
			return err
		}
		if line == oversized {
			reply(w, nil, nil, &rpcError{-32600, "request too large"})
			continue
		}
		if line == "" {
			continue
		}
		var req request
		if err := json.Unmarshal([]byte(line), &req); err != nil {
			reply(w, nil, nil, &rpcError{-32700, "parse error"})
			continue
		}
		isNote := len(req.ID) == 0
		if isNote && req.Method == "tools/call" {
			continue // a notification gets no reply and must not run a tool
		}
		if isNote {
			continue // initialize, ping and tools/list as notifications: nothing to answer
		}
		switch req.Method {
		case "initialize":
			var p struct {
				ProtocolVersion string `json:"protocolVersion"`
			}
			_ = json.Unmarshal(req.Params, &p)
			if p.ProtocolVersion == "" {
				p.ProtocolVersion = "2025-03-26"
			}
			reply(w, req.ID, map[string]any{"protocolVersion": p.ProtocolVersion, "capabilities": map[string]any{"tools": map[string]any{}},
				"serverInfo": map[string]string{"name": "xerm", "version": "1"}}, nil)
		case "ping":
			reply(w, req.ID, map[string]any{}, nil)
		case "tools/list":
			reply(w, req.ID, map[string]any{"tools": s.tools()}, nil)
		case "tools/call":
			var p struct {
				Name string          `json:"name"`
				Args json.RawMessage `json:"arguments"`
			}
			_ = json.Unmarshal(req.Params, &p)
			t0 := time.Now()
			text, err := s.callTool(p.Name, p.Args)
			s.report(p.Name, err, time.Since(t0))
			if err != nil {
				reply(w, req.ID, map[string]any{"content": []map[string]string{{"type": "text", "text": err.Error()}}, "isError": true}, nil)
			} else if strings.HasPrefix(text, imagePrefix) {
				reply(w, req.ID, map[string]any{"content": []map[string]string{{"type": "image", "data": strings.TrimPrefix(text, imagePrefix), "mimeType": "image/png"}}}, nil)
			} else {
				reply(w, req.ID, map[string]any{"content": []map[string]string{{"type": "text", "text": text}}}, nil)
			}
		default:
			if !isNote {
				reply(w, req.ID, nil, &rpcError{-32601, "method not found: " + req.Method})
			}
		}
	}
}

func str(desc string) map[string]any { return map[string]any{"type": "string", "description": desc} }

func (s *Server) tools() []map[string]any {
	out := graphTools()
	if s.Call != nil {
		out = append(out, browserTools()...)
		out = append(out, captureTools()...)
		out = append(out, memoryTools()...)
		out = append(out, historyTools()...)
		out = append(out, taskTools()...)
	}
	for _, tool := range out { // JSON Schema forbids "required": null; a strict client drops the whole tool list over it
		if sch, ok := tool["inputSchema"].(map[string]any); ok {
			if r, ok := sch["required"].([]string); ok && len(r) == 0 {
				delete(sch, "required")
			}
		}
	}
	return out
}

func graphTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	return []map[string]any{
		{"name": "graph_overview", "description": "Orient yourself: files per project and the main modules (clusters) with their most central files. Call this first in an unfamiliar codebase.", "inputSchema": schema(map[string]any{})},
		{"name": "graph_find", "description": "Find where a function, class, type, heading or file is defined (file:line). Cheaper than grepping the whole tree.", "inputSchema": schema(map[string]any{"query": str("name or part of a name"), "limit": map[string]any{"type": "integer"}}, "query")},
		{"name": "graph_symbols", "description": "List the functions, classes and types defined in a file, with line numbers.", "inputSchema": schema(map[string]any{"file": str("path relative to the project, or just the file name")}, "file")},
		{"name": "graph_neighbors", "description": "What a file imports/uses/links to, and which files depend on it.", "inputSchema": schema(map[string]any{"file": str("path relative to the project, or just the file name")}, "file")},
		{"name": "graph_impact", "description": "Files that could be affected by changing this file (transitive dependents, up to depth 3).", "inputSchema": schema(map[string]any{"file": str("path relative to the project, or just the file name"), "depth": map[string]any{"type": "integer"}}, "file")},
		{"name": "graph_path", "description": "Shortest chain of connections between two files, to understand how they relate.", "inputSchema": schema(map[string]any{"from": str("file"), "to": str("file")}, "from", "to")},
	}
}

func (s *Server) query() (*graph.Query, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	home, _ := os.UserHomeDir()
	root, _ := filepath.Abs(s.Root)
	if root == "/" || root == filepath.Clean(home) || root == "." {
		return nil, fmt.Errorf("the project folder %q is too broad to map; start Claude inside a project folder", root)
	}
	if s.q == nil || time.Since(s.built) > time.Minute {
		s.g = graph.Scan([]string{root}, nil, 2000)
		s.q, s.built = graph.NewQuery(s.g), time.Now()
	}
	return s.q, nil
}

// resolve turns a path or bare file name into one node id, or explains why not.
func (s *Server) resolve(name string) (string, error) {
	name = strings.TrimSpace(name)
	if name == "" {
		return "", fmt.Errorf("a file is required")
	}
	root := filepath.Clean(s.Root)
	var exact string
	var tails []string
	for _, n := range s.g.Nodes {
		switch {
		case n.ID == name || n.Label == filepath.ToSlash(strings.TrimPrefix(name, root+"/")):
			exact = n.ID
		case n.Label == name || strings.HasSuffix(n.Label, "/"+name):
			tails = append(tails, n.Label)
		}
	}
	if exact != "" {
		return exact, nil
	}
	if len(tails) == 1 {
		return filepath.Join(root, tails[0]), nil
	}
	if len(tails) > 1 {
		sort.Strings(tails)
		return "", fmt.Errorf("%q is ambiguous; use one of: %s", name, strings.Join(tails, ", "))
	}
	return "", fmt.Errorf("file %q not found in the project map", name)
}

func (s *Server) rel(id string) string {
	if r, err := filepath.Rel(filepath.Clean(s.Root), id); err == nil {
		return filepath.ToSlash(r)
	}
	return id
}

func (s *Server) callTool(name string, raw json.RawMessage) (string, error) {
	switch name {
	case "browser_open", "browser_snapshot", "browser_click", "browser_type", "browser_press", "browser_scroll", "browser_wait", "browser_screenshot",
		"browser_navigate", "browser_tabs", "browser_switch_tab", "browser_close_tab", "browser_eval", "browser_console", "browser_audit", "browser_viewport", "browser_responsive", "browser_network":
		return s.browserTool(name, raw)
	case "capture_screenshot", "capture_record_start", "capture_record_stop", "capture_list":
		return s.captureTool(name, raw)
	case "recall", "remember":
		return s.memoryTool(name, raw)
	case "project_history", "read_conversation":
		return s.historyTool(name, raw)
	case "list_tasks", "claim_task", "report_progress":
		return s.taskTool(name, raw)
	}
	q, err := s.query()
	if err != nil {
		return "", err
	}
	var a struct {
		Query string `json:"query"`
		Limit int    `json:"limit"`
		File  string `json:"file"`
		Depth int    `json:"depth"`
		From  string `json:"from"`
		To    string `json:"to"`
	}
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &a)
	}
	var b strings.Builder
	switch name {
	case "graph_overview":
		return q.Overview(12), nil
	case "graph_find":
		if strings.TrimSpace(a.Query) == "" {
			return "", fmt.Errorf("query is required")
		}
		if a.Limit <= 0 || a.Limit > 50 {
			a.Limit = 15
		}
		res := q.Find(a.Query, a.Limit)
		if len(res) == 0 {
			return "no matches", nil
		}
		for _, f := range res {
			fmt.Fprintf(&b, "%s:%d  %s (%s)\n", s.rel(f.File), f.Line, f.Name, f.Kind)
		}
		return b.String(), nil
	case "graph_symbols":
		id, err := s.resolve(a.File)
		if err != nil {
			return "", err
		}
		for _, n := range s.g.Nodes {
			if n.ID == id {
				for _, sym := range n.Symbols {
					fmt.Fprintf(&b, "%d  %s %s\n", sym.Line, sym.Kind, sym.Name)
				}
			}
		}
		if b.Len() == 0 {
			return "no symbols found in " + s.rel(id), nil
		}
		return b.String(), nil
	case "graph_neighbors":
		id, err := s.resolve(a.File)
		if err != nil {
			return "", err
		}
		in, out := q.Neighbors(id)
		fmt.Fprintf(&b, "%s\nuses / imports / links to:\n", s.rel(id))
		for _, n := range out {
			fmt.Fprintf(&b, "  %s (%s)\n", s.rel(n.Other), n.Kind)
		}
		b.WriteString("used by:\n")
		for _, n := range in {
			fmt.Fprintf(&b, "  %s (%s)\n", s.rel(n.Other), n.Kind)
		}
		return b.String(), nil
	case "graph_impact":
		id, err := s.resolve(a.File)
		if err != nil {
			return "", err
		}
		if a.Depth <= 0 || a.Depth > 5 {
			a.Depth = 3
		}
		imp := q.Impact(id, a.Depth)
		if len(imp) == 0 {
			return "nothing else in the project depends on " + s.rel(id), nil
		}
		fmt.Fprintf(&b, "changing %s may affect %d file(s):\n", s.rel(id), len(imp))
		for _, f := range imp {
			fmt.Fprintf(&b, "  %s\n", s.rel(f))
		}
		return b.String(), nil
	case "graph_path":
		from, err := s.resolve(a.From)
		if err != nil {
			return "", err
		}
		to, err := s.resolve(a.To)
		if err != nil {
			return "", err
		}
		p := q.Path(from, to)
		if len(p) == 0 {
			return fmt.Sprintf("no path between %s and %s", s.rel(from), s.rel(to)), nil
		}
		var parts []string
		for _, id := range p {
			parts = append(parts, s.rel(id))
		}
		return strings.Join(parts, " -> "), nil
	}
	return "", fmt.Errorf("unknown tool %q", name)
}

const maxRequest = 8 << 20

// oversized is what readLine returns for a line that was too long to keep.
const oversized = "\x00oversized"

// readLine returns the next line; a line longer than max is skipped (returned as "" with no error) instead
// of ending the whole server.
func readLine(br *bufio.Reader, max int) (string, error) {
	var buf []byte
	skipped := false
	for {
		chunk, isPrefix, err := br.ReadLine()
		if err != nil {
			return strings.TrimSpace(string(buf)), err
		}
		if !skipped {
			buf = append(buf, chunk...)
			if len(buf) > max {
				buf, skipped = nil, true
			}
		}
		if !isPrefix {
			if skipped {
				return oversized, nil
			}
			return strings.TrimSpace(string(buf)), nil
		}
	}
}

// ToolDesc names one tool the server offers.
type ToolDesc struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	NeedsDaemon bool   `json:"needs_daemon"`
}

// Catalog lists every tool xerm's MCP server can offer (the board shows it next to how often each is used).
func Catalog() []ToolDesc {
	var out []ToolDesc
	add := func(list []map[string]any, daemon bool) {
		for _, t := range list {
			out = append(out, ToolDesc{Name: t["name"].(string), Description: t["description"].(string), NeedsDaemon: daemon})
		}
	}
	add(graphTools(), false)
	add(browserTools(), true)
	add(captureTools(), true)
	add(memoryTools(), true)
	add(historyTools(), true)
	add(taskTools(), true)
	return out
}

// report tells the daemon about one tool call, so the board can show usage and problems. Best effort: a
// daemon that is not there, or slow, never delays or fails the tool.
func (s *Server) report(tool string, err error, took time.Duration) {
	if s.Call == nil || s.NoReport {
		return
	}
	msg := ""
	if err != nil {
		msg = err.Error()
		if len(msg) > 200 {
			msg = msg[:200]
		}
	}
	abs, _ := filepath.Abs(s.Root)
	go func() {
		_, _ = s.Call("mcp.log", map[string]any{"tool": tool, "ok": err == nil, "ms": took.Milliseconds(), "err": msg,
			"agent": os.Getenv("XERM_AGENT"), "project": abs})
	}()
}
