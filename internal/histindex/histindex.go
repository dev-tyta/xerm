// Package histindex lists every agent conversation found on the machine (Claude Code in any account, Gemini CLI,
// Codex, Antigravity, OpenCode) as one searchable list, reading only the start and the end of each file so a
// large history stays cheap. The list is cached on disk and only changed files are read again.
package histindex

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"xerm/internal/opencode"
)

// Entry is one conversation.
type Entry struct {
	SID     string `json:"sid"`
	Agent   string `json:"agent"`
	CWD     string `json:"cwd,omitempty"`
	Title   string `json:"title,omitempty"`
	Asked   string `json:"asked,omitempty"` // the first thing the user asked
	Last    string `json:"last,omitempty"`  // how the conversation ended
	FirstTS int64  `json:"first_ts,omitempty"`
	LastTS  int64  `json:"last_ts"`
	Path    string `json:"path,omitempty"` // the transcript file, when there is one
	Size    int64  `json:"size,omitempty"`
	MTime   int64  `json:"mtime,omitempty"`
}

// Sources says where to look. An empty field skips that source.
type Sources struct {
	ClaudeDirs []string // config folders: ~/.claude, ~/.claude-personal, ...
	GeminiTmp  string   // ~/.gemini/tmp
	CodexIndex string   // ~/.codex/session_index.jsonl
	AgyHistory string   // ~/.gemini/antigravity-cli/history.jsonl
	OpenCodeDB string   // ~/.local/share/opencode/opencode.db
}

// DefaultSources are the usual places under home.
func DefaultSources(home string) Sources {
	var dirs []string
	m, _ := filepath.Glob(filepath.Join(home, ".claude*"))
	for _, d := range m {
		if fi, err := os.Stat(filepath.Join(d, "projects")); err == nil && fi.IsDir() {
			dirs = append(dirs, d)
		}
	}
	return Sources{ClaudeDirs: dirs, GeminiTmp: filepath.Join(home, ".gemini", "tmp"), CodexIndex: filepath.Join(home, ".codex", "session_index.jsonl"),
		AgyHistory: filepath.Join(home, ".gemini", "antigravity-cli", "history.jsonl"), OpenCodeDB: filepath.Join(home, ".local", "share", "opencode", "opencode.db")}
}

// Index builds and serves the list.
type Index struct {
	Cache string // JSON file; empty = memory only
	mu    sync.Mutex
	list  []Entry
}

const (
	headCap = 256 << 10
	tailCap = 128 << 10
	maxLine = 1 << 20
)

func clip(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

func parseTS(s string) int64 {
	for _, layout := range []string{time.RFC3339Nano, time.RFC3339} {
		if t, err := time.Parse(layout, s); err == nil {
			return t.Unix()
		}
	}
	return 0
}

// lines yields the lines of a byte slice that are short enough to decode.
func lines(b []byte) [][]byte {
	var out [][]byte
	for _, l := range bytes.Split(b, []byte{'\n'}) {
		if len(l) > 0 && len(l) <= maxLine {
			out = append(out, l)
		}
	}
	return out
}

func readEnds(path string) (head, tail []byte, size int64, mtime int64, err error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, nil, 0, 0, err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return nil, nil, 0, 0, err
	}
	size, mtime = fi.Size(), fi.ModTime().Unix()
	head = make([]byte, min64(size, headCap))
	n, _ := io.ReadFull(f, head)
	head = head[:n]
	if size > headCap {
		t := min64(size-headCap, tailCap)
		tail = make([]byte, t)
		m, _ := f.ReadAt(tail, size-t)
		tail = tail[:m]
		if i := bytes.IndexByte(tail, '\n'); i >= 0 { // drop the cut first line
			tail = tail[i+1:]
		}
	} else {
		tail = head
	}
	return head, tail, size, mtime, nil
}

func min64(a, b int64) int64 {
	if a < b {
		return a
	}
	return b
}

func textOf(raw json.RawMessage) string {
	var s string
	if json.Unmarshal(raw, &s) == nil {
		return s
	}
	var parts []struct {
		Type string `json:"type"`
		Text string `json:"text"`
	}
	if json.Unmarshal(raw, &parts) == nil {
		var b strings.Builder
		for _, p := range parts {
			if p.Text != "" && (p.Type == "" || p.Type == "text") {
				b.WriteString(p.Text + " ")
			}
		}
		return b.String()
	}
	return ""
}

func claudeEntry(path string, size, mtime int64, head, tail []byte) (Entry, bool) {
	e := Entry{SID: strings.TrimSuffix(filepath.Base(path), ".jsonl"), Agent: "claude", Path: path, Size: size, MTime: mtime}
	type rec struct {
		Type        string `json:"type"`
		TS          string `json:"timestamp"`
		CWD         string `json:"cwd"`
		IsSidechain bool   `json:"isSidechain"`
		IsMeta      bool   `json:"isMeta"`
		Title       string `json:"aiTitle"`
		Message     struct {
			Content json.RawMessage `json:"content"`
		} `json:"message"`
	}
	for _, l := range lines(head) {
		var r rec
		if json.Unmarshal(l, &r) != nil || r.IsSidechain {
			continue
		}
		if r.Title != "" && e.Title == "" {
			e.Title = r.Title
		}
		if r.CWD != "" && e.CWD == "" {
			e.CWD = r.CWD
		}
		if e.FirstTS == 0 {
			e.FirstTS = parseTS(r.TS)
		}
		if r.Type == "user" && !r.IsMeta && e.Asked == "" {
			if t := strings.TrimSpace(textOf(r.Message.Content)); t != "" && !strings.HasPrefix(t, "<") {
				e.Asked = clip(t, 300)
			}
		}
		if e.Asked != "" && e.CWD != "" && e.Title != "" {
			break
		}
	}
	for _, l := range lines(tail) {
		var r rec
		if json.Unmarshal(l, &r) != nil || r.IsSidechain {
			continue
		}
		if ts := parseTS(r.TS); ts > e.LastTS {
			e.LastTS = ts
		}
		if r.Title != "" {
			e.Title = r.Title
		}
		if r.Type == "assistant" {
			var blocks []struct {
				Type string `json:"type"`
				Text string `json:"text"`
			}
			if json.Unmarshal(r.Message.Content, &blocks) == nil {
				for _, b := range blocks {
					if b.Type == "text" && strings.TrimSpace(b.Text) != "" {
						e.Last = clip(b.Text, 300)
					}
				}
			}
		}
	}
	if e.LastTS == 0 {
		e.LastTS = mtime
	}
	return e, e.Asked != "" || e.Title != ""
}

func geminiEntry(path, projectRoot string, size, mtime int64, head, tail []byte) (Entry, bool) {
	e := Entry{Agent: "gemini", Path: path, Size: size, MTime: mtime, CWD: projectRoot}
	type rec struct {
		SessionID string          `json:"sessionId"`
		Start     string          `json:"startTime"`
		Updated   string          `json:"lastUpdated"`
		Type      string          `json:"type"`
		TS        string          `json:"timestamp"`
		Content   json.RawMessage `json:"content"`
		Set       struct {
			Messages []struct {
				Type    string          `json:"type"`
				TS      string          `json:"timestamp"`
				Content json.RawMessage `json:"content"`
			} `json:"messages"`
		} `json:"$set"`
	}
	userText := func(raw json.RawMessage) string {
		t := strings.TrimSpace(textOf(raw))
		if strings.HasPrefix(t, "<session_context>") || strings.HasPrefix(t, "<") && len(t) < 200 {
			return "" // the setup text the Gemini CLI sends itself is not a question
		}
		return clip(t, 300)
	}
	for _, l := range lines(head) {
		var r rec
		if json.Unmarshal(l, &r) != nil {
			continue
		}
		for _, m := range r.Set.Messages { // the API-server format keeps whole message lists in $set records
			if m.Type == "user" && e.Asked == "" {
				e.Asked = userText(m.Content)
			}
		}
		if r.SessionID != "" {
			e.SID = r.SessionID
			e.FirstTS = parseTS(r.Start)
		}
		if r.Type == "user" && e.Asked == "" {
			e.Asked = userText(r.Content)
		}
		if e.Asked != "" {
			break
		}
	}
	for _, l := range lines(tail) {
		var r rec
		if json.Unmarshal(l, &r) != nil {
			continue
		}
		for _, m := range r.Set.Messages {
			if m.Type == "gemini" {
				if t := clip(textOf(m.Content), 300); t != "" {
					e.Last = t
				}
			}
		}
		if ts := parseTS(r.TS); ts > e.LastTS {
			e.LastTS = ts
		}
		if r.Type == "gemini" {
			if t := clip(textOf(r.Content), 300); t != "" {
				e.Last = t
			}
		}
	}
	if e.SID == "" {
		e.SID = strings.TrimSuffix(filepath.Base(path), ".jsonl")
	} else if e.SID == "a2a-server" { // the Gemini API server runs many automated sessions under one name
		e.SID = "gemini-" + strings.TrimSuffix(filepath.Base(path), ".jsonl")
	}
	if e.LastTS == 0 {
		e.LastTS = mtime
	}
	return e, e.Asked != ""
}

// Build reads every source and returns the full list, newest first. Files whose size and time did not change
// since the previous build are taken from prev instead of being read.
func Build(src Sources, prev []Entry) []Entry {
	old := map[string]Entry{}
	for _, e := range prev {
		if e.Path != "" {
			old[e.Path] = e
		}
	}
	reuse := func(path string, size, mtime int64) (Entry, bool) {
		e, ok := old[path]
		return e, ok && e.Size == size && e.MTime == mtime
	}
	var out []Entry
	for _, d := range src.ClaudeDirs {
		files, _ := filepath.Glob(filepath.Join(d, "projects", "*", "*.jsonl"))
		for _, p := range files {
			fi, err := os.Stat(p)
			if err != nil || !fi.Mode().IsRegular() {
				continue
			}
			if e, ok := reuse(p, fi.Size(), fi.ModTime().Unix()); ok {
				out = append(out, e)
				continue
			}
			head, tail, size, mt, err := readEnds(p)
			if err != nil {
				continue
			}
			if e, ok := claudeEntry(p, size, mt, head, tail); ok {
				out = append(out, e)
			}
		}
	}
	if src.GeminiTmp != "" {
		files, _ := filepath.Glob(filepath.Join(src.GeminiTmp, "*", "chats", "*.jsonl"))
		for _, p := range files {
			fi, err := os.Stat(p)
			if err != nil || !fi.Mode().IsRegular() {
				continue
			}
			if e, ok := reuse(p, fi.Size(), fi.ModTime().Unix()); ok {
				out = append(out, e)
				continue
			}
			root := ""
			if b, err := os.ReadFile(filepath.Join(filepath.Dir(filepath.Dir(p)), ".project_root")); err == nil {
				root = strings.TrimSpace(string(b))
			}
			head, tail, size, mt, err := readEnds(p)
			if err != nil {
				continue
			}
			if e, ok := geminiEntry(p, root, size, mt, head, tail); ok {
				out = append(out, e)
			}
		}
	}
	out = append(out, codex(src.CodexIndex)...)
	out = append(out, agy(src.AgyHistory)...)
	if src.OpenCodeDB != "" {
		r := &opencode.Reader{DB: src.OpenCodeDB, Hours: 24 * 3650}
		now := time.Now()
		for _, v := range r.Views(now) {
			out = append(out, Entry{SID: v.SID, Agent: "opencode", CWD: v.CWD, Title: v.Title, Asked: clip(v.Prompt, 300), Last: clip(v.Text, 300), FirstTS: v.FirstTS, LastTS: v.LastTS})
		}
	}
	// the same conversation can be reachable through several paths (links between project folders): keep one
	best := map[string]int{}
	var uniq []Entry
	for _, e := range out {
		if i, ok := best[e.Agent+"|"+e.SID]; ok {
			if e.Size > uniq[i].Size || e.LastTS > uniq[i].LastTS {
				uniq[i] = e
			}
			continue
		}
		best[e.Agent+"|"+e.SID] = len(uniq)
		uniq = append(uniq, e)
	}
	out = uniq
	sort.SliceStable(out, func(i, j int) bool { return out[i].LastTS > out[j].LastTS })
	return out
}

func codex(path string) []Entry {
	f, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer f.Close()
	var out []Entry
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), maxLine)
	for sc.Scan() {
		var r struct {
			ID, ThreadName string `json:"-"`
			I              string `json:"id"`
			N              string `json:"thread_name"`
			U              string `json:"updated_at"`
		}
		if json.Unmarshal(sc.Bytes(), &r) == nil && r.I != "" {
			out = append(out, Entry{SID: r.I, Agent: "codex", Title: clip(r.N, 120), LastTS: parseTS(r.U)})
		}
	}
	return out
}

func agy(path string) []Entry {
	f, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer f.Close()
	by := map[string]*Entry{}
	var order []string
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), maxLine)
	for sc.Scan() {
		var r struct {
			Display string `json:"display"`
			TS      int64  `json:"timestamp"`
			WS      string `json:"workspace"`
			ID      string `json:"conversationId"`
		}
		if json.Unmarshal(sc.Bytes(), &r) != nil || r.ID == "" {
			continue
		}
		e := by[r.ID]
		if e == nil {
			e = &Entry{SID: r.ID, Agent: "agy", CWD: r.WS, Asked: clip(r.Display, 300), FirstTS: r.TS / 1000}
			by[r.ID] = e
			order = append(order, r.ID)
		}
		e.Last = clip(r.Display, 300) // the last thing the user said to it
		if ts := r.TS / 1000; ts > e.LastTS {
			e.LastTS = ts
		}
	}
	var out []Entry
	for _, id := range order {
		out = append(out, *by[id])
	}
	return out
}

// Refresh rebuilds the list (reusing unchanged files) and saves it.
func (ix *Index) Refresh(src Sources) int {
	ix.mu.Lock()
	prev := ix.list
	ix.mu.Unlock()
	if prev == nil {
		prev = ix.load()
	}
	list := Build(src, prev)
	ix.mu.Lock()
	ix.list = list
	ix.mu.Unlock()
	if ix.Cache != "" {
		if b, err := json.Marshal(list); err == nil {
			tmp := ix.Cache + ".tmp"
			if os.MkdirAll(filepath.Dir(ix.Cache), 0o700) == nil && os.WriteFile(tmp, b, 0o600) == nil {
				_ = os.Rename(tmp, ix.Cache)
			}
		}
	}
	return len(list)
}

func (ix *Index) load() []Entry {
	b, err := os.ReadFile(ix.Cache)
	if err != nil {
		return nil
	}
	var l []Entry
	_ = json.Unmarshal(b, &l)
	return l
}

// All returns the current list (from the cache file when nothing was built yet).
func (ix *Index) All() []Entry {
	ix.mu.Lock()
	defer ix.mu.Unlock()
	if ix.list == nil && ix.Cache != "" {
		ix.list = ix.load()
	}
	return ix.list
}

// Filter selects entries.
type Filter struct {
	CWD   string // a project folder: conversations in it, below it, or in a parent of it
	Text  string // every word must appear in the title, the question or the ending
	Agent string
	Days  int // 0 = no limit
	Limit int
}

// Find returns the matching entries, newest first.
func Find(all []Entry, f Filter, now time.Time) []Entry {
	words := strings.Fields(strings.ToLower(f.Text))
	cut := int64(0)
	if f.Days > 0 {
		cut = now.Add(-time.Duration(f.Days) * 24 * time.Hour).Unix()
	}
	if f.Limit <= 0 || f.Limit > 100 {
		f.Limit = 30
	}
	var out []Entry
	for _, e := range all {
		if f.Agent != "" && e.Agent != f.Agent || e.LastTS < cut {
			continue
		}
		if f.CWD != "" && !within(e.CWD, f.CWD) {
			continue
		}
		hay := strings.ToLower(e.Title + " " + e.Asked + " " + e.Last)
		ok := true
		for _, w := range words {
			if !strings.Contains(hay, w) {
				ok = false
				break
			}
		}
		if ok {
			out = append(out, e)
			if len(out) == f.Limit {
				break
			}
		}
	}
	return out
}

func within(sessionCWD, project string) bool {
	if sessionCWD == "" {
		return false
	}
	s, p := filepath.Clean(sessionCWD), filepath.Clean(project)
	return s == p || strings.HasPrefix(s, p+"/") || strings.HasPrefix(p, s+"/")
}

// GeminiTurns returns the last n messages of a Gemini CLI chat file as (role, text) pairs, oldest first.
func GeminiTurns(path string, n int) [][2]string {
	f, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer f.Close()
	var out [][2]string
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), maxLine)
	for sc.Scan() {
		var r struct {
			Type    string          `json:"type"`
			Content json.RawMessage `json:"content"`
		}
		if json.Unmarshal(sc.Bytes(), &r) != nil {
			continue
		}
		role := map[string]string{"user": "user", "gemini": "assistant"}[r.Type]
		if t := strings.TrimSpace(textOf(r.Content)); role != "" && t != "" {
			out = append(out, [2]string{role, t})
		}
	}
	if len(out) > n {
		out = out[len(out)-n:]
	}
	return out
}
