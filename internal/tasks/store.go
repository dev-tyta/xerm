package tasks

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

// Store is an append-only JSONL task log: the last "put" for an id wins. Torn or corrupt lines are
// skipped; a file written by a newer schema is loaded read-only and never modified.
type Store struct {
	Path string
	Now  func() time.Time
	mu   sync.Mutex
	seq  int
}

type line struct {
	V    int    `json:"v"`
	Op   string `json:"op"`
	Task *Task  `json:"task,omitempty"`
}

// Load returns the current tasks, whether the file is read-only (newer schema seen), and any I/O error.
func (s *Store) Load() ([]Task, bool, error) {
	f, err := os.Open(s.Path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, false, nil
	}
	if err != nil {
		return nil, false, err
	}
	defer f.Close()
	byID := map[string]Task{}
	var order []string
	ro := false
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), 4<<20)
	for sc.Scan() {
		var l line
		if json.Unmarshal(sc.Bytes(), &l) != nil || l.Task == nil || l.Task.ID == "" {
			continue
		}
		if l.V > Version {
			ro = true
			continue
		}
		if _, seen := byID[l.Task.ID]; !seen {
			order = append(order, l.Task.ID)
		}
		byID[l.Task.ID] = *l.Task
	}
	out := make([]Task, 0, len(order))
	for _, id := range order {
		out = append(out, byID[id])
	}
	return out, ro, sc.Err()
}

func (s *Store) now() time.Time {
	if s.Now != nil {
		return s.Now()
	}
	return time.Now()
}

func (s *Store) put(t Task) error {
	if err := os.MkdirAll(filepath.Dir(s.Path), 0o700); err != nil {
		return err
	}
	f, err := os.OpenFile(s.Path, os.O_APPEND|os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return err
	}
	defer f.Close()
	b, _ := json.Marshal(line{V: Version, Op: "put", Task: &t})
	prefix := ""
	if fi, err := f.Stat(); err == nil && fi.Size() > 0 { // a crash may have left a torn last line
		last := make([]byte, 1)
		if _, err := f.ReadAt(last, fi.Size()-1); err == nil && last[0] != '\n' {
			prefix = "\n"
		}
	}
	_, err = f.Write([]byte(prefix + string(b) + "\n"))
	return err
}

var modelID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._/#:-]{0,80}$`)

var resumeID = regexp.MustCompile(`^[0-9a-fA-F-]{8,64}$`)

// Validate checks a task for launchability. The prompt may be empty (an interactive session).
func (t Task) Validate() error {
	if t.Prompt == "" {
		t.Prompt = "-"
	}
	return validate(t)
}

func validate(t Task) error {
	switch {
	case t.Title == "" || len(t.Title) > 200:
		return errors.New("title is required (max 200 characters)")
	case t.Prompt == "":
		return errors.New("prompt is required")
	case t.Project == "" || t.Project[0] != '/':
		return errors.New("project must be an absolute directory")
	case len(t.Prompt) > 64<<10:
		return errors.New("prompt is too long (max 64 KB)")
	case t.ConfigDir != "" && (!filepath.IsAbs(t.ConfigDir) || strings.Contains(t.ConfigDir, "..")):
		return errors.New("invalid account folder")
	case t.Resume != "" && !resumeID.MatchString(t.Resume):
		return errors.New("invalid session id to resume")
	case t.Agent != "" && t.Agent != "claude" && t.Agent != "opencode":
		return errors.New("only the claude and opencode agents can be launched")
	case t.Model != "" && !modelID.MatchString(t.Model):
		return errors.New("invalid model name")
	case t.Mode != "" && t.Mode != "default" && t.Mode != "plan" && t.Mode != "acceptEdits":
		return errors.New("mode must be default, plan or acceptEdits")
	}
	for _, d := range t.DependsOn {
		if d == t.ID && t.ID != "" {
			return errors.New("a task cannot depend on itself")
		}
	}
	return nil
}

func (s *Store) writable() ([]Task, error) {
	cur, ro, err := s.Load()
	if err != nil {
		return nil, err
	}
	if ro {
		return nil, errors.New("tasks file was written by a newer xerm; refusing to modify it")
	}
	return cur, nil
}

// Add stores a new draft task and returns it with its id.
func (s *Store) Add(t Task) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := validate(t); err != nil {
		return Task{}, err
	}
	cur, err := s.writable()
	if err != nil {
		return Task{}, err
	}
	s.seq++
	t.ID = fmt.Sprintf("t%d-%d", s.now().Unix(), len(cur)+s.seq)
	t.State = Draft
	t.CreatedAt = s.now().Unix()
	if t.Schedule != "" {
		sc, err := ParseSchedule(t.Schedule)
		if err != nil {
			return Task{}, err
		}
		t.NextRun = sc.Next(s.now(), time.Local).Unix()
	}
	return t, s.put(t)
}

// SetState moves a task along its allowed transitions.
func (s *Store) SetState(id string, to State) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur, err := s.writable()
	if err != nil {
		return Task{}, err
	}
	for _, t := range cur {
		if t.ID != id {
			continue
		}
		if !CanMove(t.State, to) {
			return Task{}, fmt.Errorf("a %s task cannot become %s", t.State, to)
		}
		t.State = to
		if to == Running {
			t.StartedAt = s.now().Unix()
		}
		return t, s.put(t)
	}
	return Task{}, errors.New("unknown task")
}

// Start records that a queued task's agent was launched.
func (s *Store) Start(id, sessionID, tmux string) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur, err := s.writable()
	if err != nil {
		return Task{}, err
	}
	for _, t := range cur {
		if t.ID == id {
			if t.State != Queued {
				return Task{}, fmt.Errorf("a %s task cannot be started", t.State)
			}
			t.State, t.SessionID, t.Tmux, t.StartedAt = Running, sessionID, tmux, s.now().Unix()
			return t, s.put(t)
		}
	}
	return Task{}, errors.New("unknown task")
}

// Progress records a one-line note from the agent doing a running task; done ends the task.
func (s *Store) Progress(id, note string, done bool) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur, err := s.writable()
	if err != nil {
		return Task{}, err
	}
	for _, t := range cur {
		if t.ID != id {
			continue
		}
		if t.State != Running {
			return Task{}, fmt.Errorf("a %s task takes no progress notes", t.State)
		}
		note = strings.Join(strings.Fields(note), " ")
		if r := []rune(note); len(r) > 500 {
			note = string(r[:500])
		}
		t.Progress, t.ProgressAt = note, s.now().Unix()
		if done {
			t.State = Done
		}
		return t, s.put(t)
	}
	return Task{}, errors.New("unknown task")
}

// Update replaces the editable fields of a draft or queued task.
func (s *Store) Update(t Task) (Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := validate(t); err != nil {
		return Task{}, err
	}
	cur, err := s.writable()
	if err != nil {
		return Task{}, err
	}
	for _, old := range cur {
		if old.ID == t.ID {
			if old.State != Draft && old.State != Queued {
				return Task{}, errors.New("only draft or queued tasks can be edited")
			}
			t.State, t.CreatedAt, t.SessionID, t.StartedAt = old.State, old.CreatedAt, old.SessionID, old.StartedAt
			if old.State == Queued {
				t.State = Draft // an edited task must be queued (approved) again
			}
			return t, s.put(t)
		}
	}
	return Task{}, errors.New("unknown task")
}

// Compact rewrites the log with the latest record of each task and drops finished or cancelled tasks older
// than keepDays. A file written by a newer xerm is left alone.
func (s *Store) Compact(now time.Time, keepDays int) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur, ro, err := s.Load()
	if err != nil || ro {
		return err
	}
	cut := now.Add(-time.Duration(keepDays) * 24 * time.Hour).Unix()
	var out []byte
	for _, t := range cur {
		if (t.State == Done || t.State == Cancelled) && t.CreatedAt < cut && t.StartedAt < cut {
			continue
		}
		b, _ := json.Marshal(line{V: Version, Op: "put", Task: &t})
		out = append(append(out, b...), '\n')
	}
	tmp := s.Path + ".tmp"
	if err := os.WriteFile(tmp, out, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, s.Path)
}

// SpawnDue creates a queued copy of every recurring template whose time has come and moves the template's
// next run forward. Missed runs collapse into one: a daemon that was off for a day does not queue 24 tasks.
// Copies are only queued; starting them still needs approval (or the within-hours policy).
func (s *Store) SpawnDue(now time.Time, loc *time.Location) ([]Task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur, err := s.writable()
	if err != nil {
		return nil, err
	}
	var kids []Task
	for _, tpl := range cur {
		if tpl.Schedule == "" || tpl.State == Cancelled || tpl.NextRun == 0 || now.Unix() < tpl.NextRun {
			continue
		}
		sc, err := ParseSchedule(tpl.Schedule)
		if err != nil {
			continue
		}
		s.seq++
		kid := tpl
		kid.ID = fmt.Sprintf("t%d-%d", now.Unix(), len(cur)+len(kids)+s.seq)
		kid.Title = tpl.Title + " · " + now.In(loc).Format("Jan 2 15:04")
		kid.State, kid.Schedule, kid.NextRun, kid.CreatedAt = Queued, "", 0, now.Unix()
		kid.SessionID, kid.Tmux, kid.StartedAt = "", "", 0
		if err := s.put(kid); err != nil {
			return kids, err
		}
		tpl.NextRun = sc.Next(now, loc).Unix()
		if err := s.put(tpl); err != nil {
			return kids, err
		}
		kids = append(kids, kid)
	}
	return kids, nil
}
