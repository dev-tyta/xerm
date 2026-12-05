// Package store keeps the in-memory state of every agent session and builds the views clients see.
package store

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"

	"xerm/internal/dropin"
	"xerm/internal/session"
	"xerm/internal/transcript"
)

type entry struct {
	r *transcript.Reader
	s session.Session
}

// Store scans the Claude projects directory and the drop-in directory.
// Root is one Claude config folder's projects directory and the account name it belongs to.
type Root struct{ Path, Account, ID string }

type Store struct {
	roots   []Root
	dropDir string
	mu      sync.Mutex
	files   map[string]*entry

	// GlobEvery (0 = off) reuses the project folder listing, and the "this file is old" verdict, between
	// scans: listing every transcript folder on each 3-second tick is real work on a large history.
	GlobEvery time.Duration
	globAt    time.Time
	globPaths []string
	globAcct  map[string]string
	oldUntil  map[string]time.Time
	where     map[string]whereEntry
}

type whereEntry struct {
	path string
	root Root
	at   time.Time
}

// New returns a Store reading transcripts from projectsRoot/*/*.jsonl and drop-ins from dropinDir.
func New(projectsRoot, dropinDir string) *Store {
	return &Store{roots: []Root{{projectsRoot, "Default", "default"}}, dropDir: dropinDir, files: map[string]*entry{}}
}

var rank = map[session.Status]int{session.Waiting: 0, session.Working: 1, session.Done: 2, session.Idle: 3}

// SetRoots replaces the transcript roots (one per Claude account).
func (st *Store) SetRoots(r []Root) {
	st.mu.Lock()
	defer st.mu.Unlock()
	if len(r) > 0 && !sameRoots(st.roots, r) {
		st.roots = append([]Root(nil), r...)
		st.where = nil
		st.globPaths = nil // a different set of folders: list them again
	}
}

func sameRoots(a, b []Root) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

var safeSID = regexp.MustCompile(`^[A-Za-z0-9._-]{1,80}$`) // a session id becomes part of a path below

// TranscriptRoot finds the transcript of a session id. When the same session exists in several accounts
// (it was continued under another one) the most recently modified copy wins.
func (st *Store) TranscriptRoot(sid string) (path string, root Root, ok bool) {
	if !safeSID.MatchString(sid) {
		return
	}
	st.mu.Lock()
	defer st.mu.Unlock()
	if st.GlobEvery > 0 { // opt-in: a found transcript is remembered for half a minute while its file still exists
		if c, hit := st.where[sid]; hit && time.Since(c.at) < 30*time.Second {
			if _, err := os.Stat(c.path); err == nil {
				return c.path, c.root, true
			}
		}
		defer func() {
			if ok {
				if st.where == nil || len(st.where) > 500 {
					st.where = map[string]whereEntry{}
				}
				st.where[sid] = whereEntry{path, root, time.Now()}
			}
		}()
	}
	var best time.Time
	for _, r := range st.roots {
		m, _ := filepath.Glob(filepath.Join(r.Path, "*", sid+".jsonl"))
		for _, p := range m {
			if fi, err := os.Stat(p); err == nil && (!ok || fi.ModTime().After(best)) {
				path, root, best, ok = p, r, fi.ModTime(), true
			}
		}
	}
	return
}

// Forget drops what is remembered about where a session lives (after it was copied to another account).
func (st *Store) Forget(sid string) {
	st.mu.Lock()
	delete(st.where, sid)
	st.mu.Unlock()
}

// TranscriptPath is TranscriptRoot returning the account's display name.
func (st *Store) TranscriptPath(sid string) (path, account string, ok bool) {
	p, r, ok := st.TranscriptRoot(sid)
	return p, r.Account, ok
}

// Scan returns views of sessions active within the last `hours`, needs-you first, then newest first.
func (st *Store) Scan(now time.Time, hours float64) []session.View {
	st.mu.Lock()
	defer st.mu.Unlock()
	nowF := float64(now.Unix())
	cutoff := nowF - hours*3600

	var paths []string
	acct := map[string]string{}
	if st.GlobEvery > 0 && st.globPaths != nil && now.Sub(st.globAt) < st.GlobEvery {
		paths, acct = st.globPaths, st.globAcct // the folder listing is reused for a few seconds
	} else {
		for _, r := range st.roots {
			m, _ := filepath.Glob(filepath.Join(r.Path, "*", "*.jsonl"))
			for _, p := range m {
				acct[p] = r.Account
			}
			paths = append(paths, m...)
		}
		st.globPaths, st.globAcct, st.globAt = paths, acct, now
	}
	seen := make(map[string]bool, len(paths))
	seenSID := map[string]int{}
	var viewMT []time.Time
	var views []session.View
	for _, p := range paths {
		seen[p] = true
		e := st.files[p]
		if e == nil {
			e = &entry{r: transcript.NewReader(p)}
			st.files[p] = e
		}
		if st.GlobEvery > 0 && now.Before(st.oldUntil[p]) {
			continue // known to be old: looked at again in a minute
		}
		if mtimeOld(p, cutoff) {
			if st.GlobEvery > 0 {
				if st.oldUntil == nil || len(st.oldUntil) > 5000 {
					st.oldUntil = map[string]time.Time{}
				}
				st.oldUntil[p] = now.Add(st.GlobEvery) // re-checked as often as the folder listing, so a resumed session is seen
			}
			continue
		}
		_, _ = e.r.Poll(&e.s)
		s := &e.s
		if s.CWD == "" || s.LastTS == 0 || s.Prompt == "" || s.LastTS < cutoff {
			continue
		}
		sid := strings.TrimSuffix(filepath.Base(p), ".jsonl")
		v := buildView(sid, s, nowF)
		v.Account = acct[p]
		fi, _ := os.Stat(p)
		var mt time.Time
		if fi != nil {
			mt = fi.ModTime()
		}
		if i, dup := seenSID[sid]; dup { // the same session in two accounts: keep the most recently written copy
			if mt.After(viewMT[i]) || (mt.Equal(viewMT[i]) && v.LastTS > views[i].LastTS) {
				views[i], viewMT[i] = v, mt
			}
			continue
		}
		seenSID[sid] = len(views)
		viewMT = append(viewMT, mt)
		views = append(views, v)
	}
	for p := range st.files {
		if !seen[p] {
			delete(st.files, p)
		}
	}
	views = append(views, dropin.Read(st.dropDir, now, hours)...)
	sort.SliceStable(views, func(i, j int) bool {
		if rank[views[i].Status] != rank[views[j].Status] {
			return rank[views[i].Status] < rank[views[j].Status]
		}
		return views[i].AgeSec < views[j].AgeSec
	})
	return views
}

func buildView(sid string, s *session.Session, nowF float64) session.View {
	cwd := strings.TrimRight(s.CWD, "/")
	project := filepath.Base(cwd)
	if project == "." || project == "/" || project == "" {
		project = s.CWD
	}
	v := session.View{
		SID: sid, Agent: "claude", Project: project, CWD: s.CWD, Branch: s.Branch, Title: s.Title,
		Prompt: s.Prompt, Text: s.Text, Status: session.StatusOf(s, nowF), ToolCalls: s.ToolCalls,
		FirstTS: int64(s.FirstTS), LastTS: int64(s.LastTS),
		Tasks: append([]session.Task{}, s.Tasks...), Files: append([]string{}, s.Files...),
		Activity: activity(s, nowF), Method: copyMethod(s.Method),
		ResumeCmd: "cd " + shQuote(s.CWD) + " && claude --resume " + sid,
	}
	if v.FirstTS == 0 {
		v.FirstTS = v.LastTS
	}
	if age := nowF - s.LastTS; age > 0 {
		v.AgeSec = int(age)
	}
	if p := s.Pending; p != nil {
		c := *p
		v.Now = &c
		ts := p.TS
		if run := nowF - ts; run > 0 {
			v.NowSecs = int(run)
		}
	}
	return v
}

func shQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

func activity(s *session.Session, nowF float64) []int {
	nowSlot := int64(nowF) / 600
	out := make([]int, dropin.Slots)
	for i := range out {
		out[i] = s.Buckets[nowSlot-dropin.Slots+1+int64(i)]
	}
	return out
}

func copyMethod(m session.Method) session.Method {
	c := session.Method{Mode: m.Mode, Model: m.Model, ContextTokens: m.ContextTokens,
		Skills: map[string]int{}, SubAgents: map[string]int{}, Hooks: map[string]int{}, MCP: map[string]map[string]int{}}
	for k, v := range m.Skills {
		c.Skills[k] = v
	}
	for k, v := range m.SubAgents {
		c.SubAgents[k] = v
	}
	for k, v := range m.Hooks {
		c.Hooks[k] = v
	}
	for k, tools := range m.MCP {
		c.MCP[k] = map[string]int{}
		for t, n := range tools {
			c.MCP[k][t] = n
		}
	}
	return c
}

// mtimeOld reports whether the file is unreadable or older than the cutoff (unix seconds).
func mtimeOld(p string, cutoff float64) bool {
	fi, err := os.Stat(p)
	return err != nil || float64(fi.ModTime().Unix()) < cutoff
}

// Backfill returns project -> slot -> events for the last `days` days across all transcripts, for
// seeding the hours history. It streams whole files, so call it once (off the scan path).
func (st *Store) Backfill(now time.Time, days int) map[string]map[int64]int {
	from := now.Add(-time.Duration(days) * 24 * time.Hour).Unix()
	var paths []string
	for _, r := range st.roots {
		m, _ := filepath.Glob(filepath.Join(r.Path, "*", "*.jsonl"))
		paths = append(paths, m...)
	}
	out := map[string]map[int64]int{}
	for _, p := range paths {
		if mtimeOld(p, float64(from)) {
			continue
		}
		cwd, slots, err := transcript.Slots(p, from)
		if err != nil || cwd == "" || len(slots) == 0 {
			continue
		}
		proj := filepath.Base(strings.TrimRight(cwd, "/"))
		m := out[proj]
		if m == nil {
			m = map[int64]int{}
			out[proj] = m
		}
		for s, n := range slots {
			m[s] += n
		}
	}
	return out
}
