// Package convo turns Claude Code transcripts into readable conversation threads: turns with their tool
// runs grouped, plus a "what it did" summary. Large transcripts are read from the end, one page at a time.
package convo

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"
	"time"
)

// ToolGroup is a run of the same kind of tool use inside one assistant turn.
type ToolGroup struct {
	Kind  string   `json:"kind"`
	Count int      `json:"count"`
	Names []string `json:"names,omitempty"` // skill names, MCP servers
	Text  string   `json:"label"`           // human text, filled in when a thread is returned
}

// Label is the short human text for the group.
func (g ToolGroup) Label() string {
	n := g.Count
	pl := func(one, many string) string {
		if n == 1 {
			return fmt.Sprintf("%d %s", n, one)
		}
		return fmt.Sprintf("%d %s", n, many)
	}
	switch g.Kind {
	case "read":
		return "read " + pl("file", "files")
	case "search":
		return "searched " + pl("time", "times")
	case "command":
		return "ran " + pl("command", "commands")
	case "edit":
		return "edited " + pl("file", "files")
	case "skill":
		return "skill " + strings.Join(g.Names, ", ")
	case "agent":
		return "ran " + pl("sub-agent", "sub-agents")
	case "mcp":
		return "used " + pl("MCP call", "MCP calls")
	case "plan":
		return "updated the plan"
	}
	return "used " + pl("tool", "tools")
}

// Turn is one user message or one assistant reply (with everything it did).
type Turn struct {
	Role  string      `json:"role"`
	TS    int64       `json:"ts"`
	Text  string      `json:"text"`
	Tools []ToolGroup `json:"tools,omitempty"`
}

// FileChange is a file touched by Edit/Write with line counts.
type FileChange struct {
	Path    string `json:"path"`
	Added   int    `json:"added"`
	Removed int    `json:"removed"`
}

// Summary is "what it did" over the returned turns.
type Summary struct {
	Files         []FileChange   `json:"files"`
	ToolCalls     int            `json:"tool_calls"`
	SubAgents     int            `json:"sub_agents"`
	MCP           map[string]int `json:"mcp"`
	Skills        map[string]int `json:"skills"`
	OpenQuestions []string       `json:"open_questions"`
}

// Thread is a page of a conversation.
type Thread struct {
	Turns     []Turn  `json:"turns"`
	Summary   Summary `json:"summary"`
	HasMore   bool    `json:"has_more"`
	BytesRead int64   `json:"bytes_read"`
}

type record struct {
	Type        string `json:"type"`
	Timestamp   string `json:"timestamp"`
	IsSidechain bool   `json:"isSidechain"`
	Message     struct {
		Content json.RawMessage `json:"content"`
	} `json:"message"`
}

type block struct {
	Type  string          `json:"type"`
	Text  string          `json:"text"`
	Name  string          `json:"name"`
	Input json.RawMessage `json:"input"`
}

func kindOf(name string) string {
	switch {
	case strings.HasPrefix(name, "mcp__"):
		return "mcp"
	}
	switch name {
	case "Read", "NotebookRead":
		return "read"
	case "Grep", "Glob":
		return "search"
	case "Bash", "BashOutput":
		return "command"
	case "Edit", "Write", "MultiEdit", "NotebookEdit":
		return "edit"
	case "Skill":
		return "skill"
	case "Task", "Agent":
		return "agent"
	case "TodoWrite", "TaskCreate", "TaskUpdate":
		return "plan"
	}
	return "other"
}

func lines(s string) int {
	if s == "" {
		return 0
	}
	return strings.Count(strings.TrimRight(s, "\n"), "\n") + 1
}

type builder struct {
	turns []Turn
	sum   Summary
	files map[string]*FileChange
	order []string
}

func (b *builder) addTool(cur *Turn, bl block) {
	b.sum.ToolCalls++
	k := kindOf(bl.Name)
	name := ""
	switch k {
	case "skill":
		var in struct {
			Skill string `json:"skill"`
		}
		_ = json.Unmarshal(bl.Input, &in)
		name = in.Skill
		b.sum.Skills[name]++
	case "mcp":
		parts := strings.SplitN(bl.Name, "__", 3)
		if len(parts) >= 2 {
			name = parts[1]
			b.sum.MCP[name]++
		}
	case "agent":
		b.sum.SubAgents++
	case "edit":
		var in struct {
			Path string `json:"file_path"`
			Old  string `json:"old_string"`
			New  string `json:"new_string"`
			Body string `json:"content"`
		}
		if json.Unmarshal(bl.Input, &in) == nil && in.Path != "" {
			f := b.files[in.Path]
			if f == nil {
				f = &FileChange{Path: in.Path}
				b.files[in.Path] = f
				b.order = append(b.order, in.Path)
			}
			f.Added += lines(in.New) + lines(in.Body)
			f.Removed += lines(in.Old)
		}
	}
	for i := range cur.Tools {
		if cur.Tools[i].Kind == k {
			cur.Tools[i].Count++
			if name != "" {
				cur.Tools[i].Names = appendUnique(cur.Tools[i].Names, name)
			}
			return
		}
	}
	g := ToolGroup{Kind: k, Count: 1}
	if name != "" {
		g.Names = []string{name}
	}
	cur.Tools = append(cur.Tools, g)
}

func appendUnique(s []string, v string) []string {
	for _, x := range s {
		if x == v {
			return s
		}
	}
	return append(s, v)
}

func parseTS(s string) int64 {
	t, err := time.Parse(time.RFC3339, s)
	if err != nil {
		return 0
	}
	return t.Unix()
}

// parse builds turns from complete JSONL lines.
func parse(data []byte) *builder {
	b := &builder{files: map[string]*FileChange{}, sum: Summary{MCP: map[string]int{}, Skills: map[string]int{}}}
	var cur *Turn
	flush := func() {
		if cur != nil {
			b.turns = append(b.turns, *cur)
			cur = nil
		}
	}
	for _, line := range bytes.Split(data, []byte("\n")) {
		var r record
		if len(line) == 0 || len(line) > maxLineBytes || json.Unmarshal(line, &r) != nil || r.IsSidechain {
			continue
		}
		ts := parseTS(r.Timestamp)
		switch r.Type {
		case "user":
			var s string
			if json.Unmarshal(r.Message.Content, &s) == nil {
				flush()
				b.turns = append(b.turns, Turn{Role: "user", TS: ts, Text: s})
				continue
			}
			var bls []block
			if json.Unmarshal(r.Message.Content, &bls) != nil {
				continue
			}
			var txt []string
			for _, bl := range bls {
				if bl.Type == "text" && bl.Text != "" {
					txt = append(txt, bl.Text)
				}
			}
			if len(txt) > 0 {
				flush()
				b.turns = append(b.turns, Turn{Role: "user", TS: ts, Text: strings.Join(txt, "\n")})
			}
		case "assistant":
			var bls []block
			if json.Unmarshal(r.Message.Content, &bls) != nil {
				continue
			}
			if cur == nil {
				cur = &Turn{Role: "assistant", TS: ts}
			}
			for _, bl := range bls {
				switch bl.Type {
				case "text":
					if t := strings.TrimSpace(bl.Text); t != "" {
						if cur.Text != "" {
							cur.Text += "\n\n"
						}
						cur.Text += t
					}
				case "tool_use":
					b.addTool(cur, bl)
				}
			}
		}
	}
	flush()
	return b
}

// maxLoadBytes bounds what one Load reads from the end of a transcript (the daemon runs under a memory cap).
const maxLoadBytes = 8 << 20

// maxLineBytes: a line longer than this is skipped without being decoded (huge tool output).
const maxLineBytes = 1 << 20

// Load returns up to limit turns that happened before `before` (unix seconds; 0 = latest), newest last.
func Load(path string, limit int, before int64) (Thread, error) {
	return LoadCap(path, limit, before, maxLoadBytes)
}

// LoadCap is Load with an explicit cap on the bytes read. It reads the file backwards in growing chunks
// and never holds more than maxBytes; when the cap stops it short of the start, HasMore is true.
func LoadCap(path string, limit int, before int64, maxBytes int64) (Thread, error) {
	if strings.Contains(path, "..") || !strings.HasSuffix(path, ".jsonl") {
		return Thread{}, fmt.Errorf("not a transcript path: %q", path)
	}
	f, err := os.Open(path)
	if err != nil {
		return Thread{}, err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return Thread{}, err
	}
	size := fi.Size()
	chunk := int64(2 << 20)
	if chunk > maxBytes {
		chunk = maxBytes
	}
	for {
		start := size - chunk
		if start < 0 {
			start = 0
		}
		buf := make([]byte, size-start)
		n, _ := f.ReadAt(buf, start)
		buf = buf[:n]
		read := int64(n)
		if start > 0 { // drop the partial first line
			if i := bytes.IndexByte(buf, '\n'); i >= 0 {
				buf = buf[i+1:]
			}
		}
		b := parse(buf)
		var turns []Turn
		for _, t := range b.turns {
			if before == 0 || t.TS < before {
				turns = append(turns, t)
			}
		}
		capped := chunk >= maxBytes && start > 0
		if len(turns) > limit || start == 0 || capped {
			hasMore := start > 0 || len(turns) > limit
			if len(turns) > limit {
				turns = turns[len(turns)-limit:]
			}
			return finish(Thread{Turns: turns, HasMore: hasMore, BytesRead: read}, b), nil
		}
		chunk *= 4
		if chunk > maxBytes {
			chunk = maxBytes
		}
	}
}

var questionRe = regexp.MustCompile(`[^.!?\n]*\?`)

func finish(th Thread, b *builder) Thread {
	for i := range th.Turns {
		for j := range th.Turns[i].Tools {
			th.Turns[i].Tools[j].Text = th.Turns[i].Tools[j].Label()
		}
	}
	th.Summary = b.sum
	for _, p := range b.order {
		th.Summary.Files = append(th.Summary.Files, *b.files[p])
	}
	if th.Summary.Files == nil {
		th.Summary.Files = []FileChange{}
	}
	th.Summary.OpenQuestions = []string{}
	for i := len(th.Turns) - 1; i >= 0; i-- {
		if th.Turns[i].Role == "assistant" {
			for _, q := range questionRe.FindAllString(th.Turns[i].Text, 3) {
				if q = strings.TrimSpace(q); len(q) > 8 {
					th.Summary.OpenQuestions = append(th.Summary.OpenQuestions, q)
				}
			}
			break
		}
	}
	return th
}
