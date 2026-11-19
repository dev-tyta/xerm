package convo

import (
	"regexp"
	"sort"
	"strings"
	"sync"
)

// Source is one transcript to index. Size and MTime tell the index whether it changed.
type Source struct {
	SID, Project, Path string
	Size, MTime        int64
}

// Hit is one matching turn.
type Hit struct {
	SID     string `json:"sid"`
	Project string `json:"project"`
	TS      int64  `json:"ts"`
	Role    string `json:"role"`
	Snippet string `json:"snippet"`
}

type itrn struct {
	TS   int64
	Role string
	Text string
}

type idoc struct {
	src   Source
	turns []itrn
}

type ref struct {
	sid string
	i   int
}

// Index is an in-memory inverted index of the recent turns of every session (user prompts and agent
// text). It is rebuilt per file only when that file changes. Not persisted: it refills in the background
// after a restart.
type Index struct {
	mu     sync.Mutex
	docs   map[string]*idoc
	post   map[string]map[ref]struct{}
	Parsed int // number of file parses so far (for tests and diagnostics)
}

// NewIndex returns an empty index.
func NewIndex() *Index {
	return &Index{docs: map[string]*idoc{}, post: map[string]map[ref]struct{}{}}
}

const (
	maxTurnsPerDoc = 200
	maxTurnChars   = 600
)

var wordRe = regexp.MustCompile(`[\p{L}\p{N}_]{2,}`)

func tokens(s string) []string {
	return wordRe.FindAllString(strings.ToLower(s), -1)
}

func (ix *Index) drop(sid string) {
	d := ix.docs[sid]
	if d == nil {
		return
	}
	for i, t := range d.turns {
		for _, w := range tokens(t.Text) {
			delete(ix.post[w], ref{sid, i})
			if len(ix.post[w]) == 0 {
				delete(ix.post, w)
			}
		}
	}
	delete(ix.docs, sid)
}

// Refresh brings the index in line with srcs: new or changed transcripts are parsed, missing ones dropped.
func (ix *Index) Refresh(srcs []Source) {
	ix.mu.Lock()
	defer ix.mu.Unlock()
	live := map[string]bool{}
	for _, s := range srcs {
		live[s.SID] = true
	}
	for sid := range ix.docs {
		if !live[sid] {
			ix.drop(sid)
		}
	}
	for _, s := range srcs {
		if d := ix.docs[s.SID]; d != nil && d.src.Size == s.Size && d.src.MTime == s.MTime {
			continue
		}
		th, err := Load(s.Path, maxTurnsPerDoc, 0)
		if err != nil {
			continue
		}
		ix.Parsed++
		ix.drop(s.SID)
		d := &idoc{src: s}
		for _, t := range th.Turns {
			txt := t.Text
			if len(txt) > maxTurnChars {
				txt = txt[:maxTurnChars]
			}
			d.turns = append(d.turns, itrn{t.TS, t.Role, txt})
		}
		ix.docs[s.SID] = d
		for i, t := range d.turns {
			for _, w := range tokens(t.Text) {
				m := ix.post[w]
				if m == nil {
					m = map[ref]struct{}{}
					ix.post[w] = m
				}
				m[ref{s.SID, i}] = struct{}{}
			}
		}
	}
}

// Search returns turns containing every query word, newest first.
func (ix *Index) Search(q string, limit int) []Hit {
	words := tokens(q)
	if len(words) == 0 || limit <= 0 {
		return nil
	}
	ix.mu.Lock()
	defer ix.mu.Unlock()
	var cand map[ref]struct{}
	for _, w := range words {
		m := ix.post[w]
		if len(m) == 0 {
			return nil
		}
		if cand == nil {
			cand = map[ref]struct{}{}
			for r := range m {
				cand[r] = struct{}{}
			}
			continue
		}
		for r := range cand {
			if _, ok := m[r]; !ok {
				delete(cand, r)
			}
		}
	}
	hits := make([]Hit, 0, len(cand))
	for r := range cand {
		d := ix.docs[r.sid]
		t := d.turns[r.i]
		hits = append(hits, Hit{SID: r.sid, Project: d.src.Project, TS: t.TS, Role: t.Role, Snippet: snippet(t.Text, words[0])})
	}
	sort.Slice(hits, func(i, j int) bool {
		if hits[i].TS != hits[j].TS {
			return hits[i].TS > hits[j].TS
		}
		return hits[i].SID < hits[j].SID
	})
	if len(hits) > limit {
		hits = hits[:limit]
	}
	return hits
}

func snippet(text, word string) string {
	i := strings.Index(strings.ToLower(text), word)
	if i < 0 {
		i = 0
	}
	a, b := i-60, i+100
	if a < 0 {
		a = 0
	}
	if b > len(text) {
		b = len(text)
	}
	s := strings.ReplaceAll(text[a:b], "\n", " ")
	if a > 0 {
		s = "…" + s
	}
	if b < len(text) {
		s += "…"
	}
	return s
}
