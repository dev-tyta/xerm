// Package memory is xerm's shared memory for agents. Every agent (Claude Code, OpenCode, later a whole fleet)
// writes short notes about a project through the same tools and reads what the others wrote, so work can be
// continued by any agent. It is a plain append-only file per project: no database, no model, no network.
package memory

import (
	"bufio"
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

// Kinds a note may have.
var Kinds = map[string]bool{"decision": true, "fact": true, "todo": true, "warning": true, "summary": true, "session": true}

const (
	maxText  = 2000
	maxTags  = 8
	keepLast = 400 // notes kept per project after compaction
	readCap  = 2 << 20
)

// Note is one piece of shared memory.
type Note struct {
	ID      string   `json:"id"`
	TS      int64    `json:"ts"`
	Agent   string   `json:"agent"`           // who wrote it: claude, opencode, ...
	SID     string   `json:"sid,omitempty"`   // the session it came from
	Fleet   string   `json:"fleet,omitempty"` // optional group name, for several agents working as a team
	Project string   `json:"project"`         // absolute project folder, or "" for notes that apply everywhere
	Kind    string   `json:"kind"`
	Text    string   `json:"text"`
	Tags    []string `json:"tags,omitempty"`
	Key     string   `json:"key,omitempty"` // a later note with the same key replaces the earlier one (session digests)
}

// Store keeps the notes under Dir.
type Store struct {
	Dir string
	Now func() time.Time
	mu  sync.Mutex
}

func (s *Store) now() time.Time {
	if s.Now != nil {
		return s.Now()
	}
	return time.Now()
}

func (s *Store) file(project string) string {
	if project == "" {
		return filepath.Join(s.Dir, "global.jsonl")
	}
	h := sha1.Sum([]byte(filepath.Clean(project)))
	return filepath.Join(s.Dir, hex.EncodeToString(h[:6])+".jsonl")
}

// Add validates and stores a note. The id and time are set here.
func (s *Store) Add(n Note) (Note, error) {
	n.Text = strings.TrimSpace(n.Text)
	switch {
	case n.Text == "":
		return Note{}, errors.New("text is required")
	case !Kinds[n.Kind]:
		return Note{}, errors.New("kind must be decision, fact, todo, warning, summary or session")
	case n.Agent == "" || len(n.Agent) > 30:
		return Note{}, errors.New("agent is required")
	case n.Project != "" && !filepath.IsAbs(n.Project):
		return Note{}, errors.New("project must be an absolute folder (or empty for everywhere)")
	}
	if r := []rune(n.Text); len(r) > maxText {
		n.Text = string(r[:maxText])
	}
	if len(n.Tags) > maxTags {
		n.Tags = n.Tags[:maxTags]
	}
	for i, t := range n.Tags {
		n.Tags[i] = strings.ToLower(strings.TrimSpace(t))
	}
	t := s.now()
	n.TS = t.Unix()
	n.ID = hex.EncodeToString(func() []byte { h := sha1.Sum([]byte(t.String() + n.Agent + n.Text)); return h[:5] }())
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := os.MkdirAll(s.Dir, 0o700); err != nil {
		return Note{}, err
	}
	f, err := os.OpenFile(s.file(n.Project), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return Note{}, err
	}
	defer f.Close()
	b, _ := json.Marshal(n)
	_, err = f.Write(append(b, '\n'))
	return n, err
}

func (s *Store) load(project string) []Note {
	f, err := os.Open(s.file(project))
	if err != nil {
		return nil
	}
	defer f.Close()
	if fi, err := f.Stat(); err == nil && fi.Size() > readCap {
		_, _ = f.Seek(fi.Size()-readCap, 0)
	}
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), 256<<10)
	var out []Note
	for sc.Scan() {
		var n Note
		if json.Unmarshal(sc.Bytes(), &n) == nil && n.Text != "" {
			out = append(out, n)
		}
	}
	// a later note with the same key replaces the earlier one
	last := map[string]int{}
	for i, n := range out {
		if n.Key != "" {
			last[n.Key] = i
		}
	}
	var kept []Note
	for i, n := range out {
		if n.Key == "" || last[n.Key] == i {
			kept = append(kept, n)
		}
	}
	return kept
}

// Query selects notes.
type Query struct {
	Project string   // the project's notes plus the global ones
	Text    string   // words that must appear (any order, case-insensitive); empty = everything
	Kinds   []string // only these kinds; empty = all
	Fleet   string   // only this fleet's notes; empty = all
	Limit   int
}

// Recall returns matching notes, newest first.
func (s *Store) Recall(q Query) []Note {
	s.mu.Lock()
	var all []Note
	if q.Project == "*" { // every project (the hub's overview)
		files, _ := filepath.Glob(filepath.Join(s.Dir, "*.jsonl"))
		for _, p := range files {
			all = append(all, s.loadPath(p)...)
		}
	} else {
		all = append(s.load(q.Project), s.load("")...)
	}
	s.mu.Unlock()
	words := strings.Fields(strings.ToLower(q.Text))
	kinds := map[string]bool{}
	for _, k := range q.Kinds {
		kinds[k] = true
	}
	var out []Note
	for _, n := range all {
		if len(kinds) > 0 && !kinds[n.Kind] || q.Fleet != "" && n.Fleet != q.Fleet {
			continue
		}
		hay := strings.ToLower(n.Text + " " + strings.Join(n.Tags, " ") + " " + n.Agent)
		ok := true
		for _, w := range words {
			if !strings.Contains(hay, w) {
				ok = false
				break
			}
		}
		if ok {
			out = append(out, n)
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].TS > out[j].TS })
	if q.Limit <= 0 || q.Limit > 50 {
		q.Limit = 15
	}
	if len(out) > q.Limit {
		out = out[:q.Limit]
	}
	return out
}

// Count returns how many notes there are and in how many project files.
func (s *Store) Count() (notes, projects int) {
	s.mu.Lock()
	defer s.mu.Unlock()
	files, _ := filepath.Glob(filepath.Join(s.Dir, "*.jsonl"))
	for _, p := range files {
		if n := len(s.loadPath(p)); n > 0 {
			notes += n
			projects++
		}
	}
	return
}

// Compact rewrites every project file keeping only the newest notes, one per key.
func (s *Store) Compact() {
	s.mu.Lock()
	defer s.mu.Unlock()
	files, _ := filepath.Glob(filepath.Join(s.Dir, "*.jsonl"))
	for _, p := range files {
		f, err := os.Open(p)
		if err != nil {
			continue
		}
		fi, _ := f.Stat()
		f.Close()
		if fi.Size() < 256<<10 {
			continue
		}
		notes := s.loadPath(p)
		if len(notes) > keepLast {
			notes = notes[len(notes)-keepLast:]
		}
		var b strings.Builder
		for _, n := range notes {
			j, _ := json.Marshal(n)
			b.Write(j)
			b.WriteByte('\n')
		}
		tmp := p + ".tmp"
		if os.WriteFile(tmp, []byte(b.String()), 0o600) == nil {
			_ = os.Rename(tmp, p)
		}
	}
}

func (s *Store) loadPath(p string) []Note {
	f, err := os.Open(p)
	if err != nil {
		return nil
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), 256<<10)
	var out []Note
	for sc.Scan() {
		var n Note
		if json.Unmarshal(sc.Bytes(), &n) == nil && n.Text != "" {
			out = append(out, n)
		}
	}
	last := map[string]int{}
	for i, n := range out {
		if n.Key != "" {
			last[n.Key] = i
		}
	}
	var kept []Note
	for i, n := range out {
		if n.Key == "" || last[n.Key] == i {
			kept = append(kept, n)
		}
	}
	return kept
}
