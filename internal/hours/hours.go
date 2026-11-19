// Package hours turns agent activity into working-hours totals. Activity is kept as 10-minute slots
// (the same epoch-aligned slots the session views use), persisted append-only, so totals survive
// restarts. History starts when the daemon first sees a session (plus its last 12 hours).
package hours

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"

	"xerm/internal/dropin"
	"xerm/internal/session"
)

const slotSec = 600

// youKey stores hands-on (keyboard/mouse) slots next to the per-project agent slots.
const youKey = "@you"

// Settings describe the user's working hours.
type Settings struct {
	StartHour int    `json:"start_hour"`
	EndHour   int    `json:"end_hour"`
	Days      []int  `json:"days"` // time.Weekday values; empty means every day
	TZ        string `json:"tz,omitempty"`
	WakaPush  bool   `json:"waka_push"` // opt-in: send non-Claude agent time to WakaTime
}

// Store persists slots.
type Store struct {
	Path string

	mu      sync.Mutex
	loaded  bool
	slots   map[string]map[int64]int // project -> slot -> tool calls
	loadErr error                    // set when the log could not be read completely
}

type rec struct {
	P string `json:"p"`
	S int64  `json:"s"`
	N int    `json:"n"`
}

func (s *Store) load() {
	if s.loaded {
		return
	}
	s.loaded, s.slots = true, map[string]map[int64]int{}
	f, err := os.Open(s.Path)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			s.loadErr = err // unreadable is not the same as empty: never rewrite the log from this
		}
		return
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), 1<<20)
	for sc.Scan() {
		var r rec
		if json.Unmarshal(sc.Bytes(), &r) == nil && r.P != "" && r.N > 0 {
			s.set(r.P, r.S, r.N)
		}
	}
	if err := sc.Err(); err != nil {
		s.loadErr = err
	}
}

func (s *Store) set(p string, slot int64, n int) bool {
	m := s.slots[p]
	if m == nil {
		m = map[int64]int{}
		s.slots[p] = m
	}
	if m[slot] >= n {
		return false
	}
	m[slot] = n
	return true
}

func (s *Store) append(rs []rec) {
	if len(rs) == 0 {
		return
	}
	if os.MkdirAll(filepath.Dir(s.Path), 0o700) != nil {
		return
	}
	f, err := os.OpenFile(s.Path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return
	}
	defer f.Close()
	if fi, err := f.Stat(); err == nil && fi.Size() > 0 { // a crash may have left a torn last line
		last := make([]byte, 1)
		if _, err := f.ReadAt(last, fi.Size()-1); err == nil && last[0] != '\n' {
			_, _ = f.Write([]byte("\n"))
		}
	}
	for _, r := range rs {
		b, _ := json.Marshal(r)
		_, _ = f.Write(append(b, '\n'))
	}
}

// Record folds the activity slots of every view into the store.
func (s *Store) Record(now time.Time, views []session.View) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	first := now.Unix()/slotSec - dropin.Slots + 1
	var add []rec
	for _, v := range views {
		if v.Project == "" {
			continue
		}
		for i, n := range v.Activity {
			if n > 0 && s.set(v.Project, first+int64(i), n) {
				add = append(add, rec{v.Project, first + int64(i), n})
			}
		}
	}
	s.append(add)
}

// Merge folds project -> slot -> events (from a history backfill) into the store.
func (s *Store) Merge(m map[string]map[int64]int) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	var add []rec
	for p, slots := range m {
		for slot, n := range slots {
			if s.set(p, slot, n) {
				add = append(add, rec{p, slot, n})
			}
		}
	}
	s.append(add)
}

// RecordWorking marks the current slot active for every project whose agent is working right now, so
// minutes spent thinking (no tool call) still count and the Today timeline stays current.
func (s *Store) RecordWorking(now time.Time, projects []string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	slot := now.Unix() / slotSec
	var add []rec
	for _, p := range projects {
		if p != "" && s.set(p, slot, 1) {
			add = append(add, rec{p, slot, 1})
		}
	}
	s.append(add)
}

// RecordHands marks the current slot as hands-on when the user was active in the last minute.
func (s *Store) RecordHands(now time.Time, idle func() (time.Duration, bool)) {
	d, ok := idle()
	if !ok || d >= time.Minute {
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	slot := now.Unix() / slotSec
	if s.set(youKey, slot, 1) {
		s.append([]rec{{youKey, slot, 1}})
	}
}

// Interval is one stretch of continuous activity.
type Interval struct{ Start, End time.Time }

// Intervals merges adjacent slots of a project in [from,to); one empty slot (10 min) splits.
func (s *Store) Intervals(project string, from, to time.Time) []Interval {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	var ks []int64
	for k := range s.slots[project] {
		if t := k * slotSec; t >= from.Unix() && t < to.Unix() {
			ks = append(ks, k)
		}
	}
	sort.Slice(ks, func(i, j int) bool { return ks[i] < ks[j] })
	var out []Interval
	for _, k := range ks {
		st, en := time.Unix(k*slotSec, 0), time.Unix((k+1)*slotSec, 0)
		if n := len(out); n > 0 && out[n-1].End.Equal(st) {
			out[n-1].End = en
			continue
		}
		out = append(out, Interval{st, en})
	}
	return out
}

// HandsIntervals is Intervals for the user's own keyboard and mouse activity, as [start,end] minutes of day.
func (s *Store) HandsIntervals(from, to time.Time) [][2]int {
	return clockMinutes(s.Intervals(youKey, from, to), from.Location())
}

// clockMinutes converts intervals to wall-clock [start,end] minutes of day, correct on DST-change days
// (elapsed time since midnight would be off by an hour after the switch).
func clockMinutes(ivs []Interval, loc *time.Location) [][2]int {
	var out [][2]int
	for _, iv := range ivs {
		s, e := iv.Start.In(loc), iv.End.In(loc)
		em := e.Hour()*60 + e.Minute()
		if em == 0 {
			em = 24 * 60
		}
		out = append(out, [2]int{s.Hour()*60 + s.Minute(), em})
	}
	return out
}

// ProjectClockIntervals is Intervals as wall-clock minutes of day for one project.
func (s *Store) ProjectClockIntervals(project string, from, to time.Time) [][2]int {
	return clockMinutes(s.Intervals(project, from, to), from.Location())
}

// Day is one weekday of the week.
type Day struct {
	Date     string         `json:"date"`
	Projects map[string]int `json:"projects"` // minutes
	Total    int            `json:"total"`
}

// Week is the Monday-to-Sunday summary containing "now".
type Week struct {
	Start          string         `json:"start"`
	Days           [7]Day         `json:"days"`
	AgentMinutes   int            `json:"agent_minutes"`
	OutsideMinutes int            `json:"outside_minutes"`
	HandsMinutes   int            `json:"hands_minutes"`
	Projects       map[string]int `json:"projects"`
}

func (set Settings) inside(t time.Time) bool {
	if h := t.Hour(); h < set.StartHour || h >= set.EndHour {
		return false
	}
	if len(set.Days) == 0 {
		return true
	}
	for _, d := range set.Days {
		if d == int(t.Weekday()) {
			return true
		}
	}
	return false
}

// Week totals the week containing now, in loc.
func (s *Store) Week(now time.Time, loc *time.Location, set Settings) Week {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	n := now.In(loc)
	back := (int(n.Weekday()) + 6) % 7
	start := time.Date(n.Year(), n.Month(), n.Day()-back, 0, 0, 0, 0, loc)
	end := time.Date(start.Year(), start.Month(), start.Day()+7, 0, 0, 0, 0, loc)
	w := Week{Start: start.Format("2006-01-02"), Projects: map[string]int{}}
	for i := range w.Days {
		d := time.Date(start.Year(), start.Month(), start.Day()+i, 0, 0, 0, 0, loc)
		w.Days[i] = Day{Date: d.Format("2006-01-02"), Projects: map[string]int{}}
	}
	for p, m := range s.slots {
		for slot := range m {
			t := time.Unix(slot*slotSec, 0).In(loc)
			if t.Before(start) || !t.Before(end) {
				continue
			}
			if p == youKey {
				w.HandsMinutes += 10
				continue
			}
			i := (int(t.Weekday()) + 6) % 7
			w.Days[i].Projects[p] += 10
			w.Days[i].Total += 10
			w.Projects[p] += 10
			w.AgentMinutes += 10
			if !set.inside(t) {
				w.OutsideMinutes += 10
			}
		}
	}
	return w
}

// Compact rewrites the log with one line per (project, slot) and drops slots older than keepDays, so the
// file stops growing with every tool call. Safe to call while the store is in use.
func (s *Store) Compact(now time.Time, keepDays int) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	if s.loadErr != nil {
		return fmt.Errorf("the hours log could not be read, so it was not rewritten: %w", s.loadErr)
	}
	cut := now.Add(-time.Duration(keepDays)*24*time.Hour).Unix() / slotSec
	var b bytes.Buffer
	for p, m := range s.slots {
		for slot, n := range m {
			if slot < cut {
				delete(m, slot)
				continue
			}
			line, _ := json.Marshal(rec{p, slot, n})
			b.Write(line)
			b.WriteByte('\n')
		}
		if len(m) == 0 {
			delete(s.slots, p)
		}
	}
	if err := os.MkdirAll(filepath.Dir(s.Path), 0o700); err != nil {
		return err
	}
	tmp := s.Path + ".tmp"
	f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0o600)
	if err != nil {
		return err
	}
	_, err = f.Write(b.Bytes())
	if err == nil {
		err = f.Sync() // the data must be on disk before it replaces the old log
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		os.Remove(tmp)
		return err
	}
	return os.Rename(tmp, s.Path)
}
