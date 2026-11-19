package tasks

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"time"
)

// Schedule is a recurring rule: "every 1d at 02:00", "every 1w at 09:30", "every 2h", "every 30m".
type Schedule struct {
	N      int
	Unit   byte // 'd', 'w', 'h', 'm'
	Hour   int
	Minute int
}

var schedRe = regexp.MustCompile(`^every (\d{1,3})([dwhm])(?: at (\d{2}):(\d{2}))?$`)

// ParseSchedule parses a schedule string.
func ParseSchedule(s string) (Schedule, error) {
	m := schedRe.FindStringSubmatch(s)
	if m == nil {
		return Schedule{}, errors.New(`schedule must look like "every 1d at 02:00" or "every 2h"`)
	}
	n, _ := strconv.Atoi(m[1])
	if n < 1 {
		return Schedule{}, errors.New("schedule interval must be at least 1")
	}
	sc := Schedule{N: n, Unit: m[2][0]}
	daily := sc.Unit == 'd' || sc.Unit == 'w'
	if daily != (m[3] != "") {
		return Schedule{}, errors.New(`days and weeks need "at HH:MM"; hours and minutes must not have it`)
	}
	if daily {
		sc.Hour, _ = strconv.Atoi(m[3])
		sc.Minute, _ = strconv.Atoi(m[4])
		if sc.Hour > 23 || sc.Minute > 59 {
			return Schedule{}, errors.New("time of day out of range")
		}
	}
	return sc, nil
}

// Next is the first run strictly after from. Day and week rules keep their wall-clock time across DST.
func (s Schedule) Next(from time.Time, loc *time.Location) time.Time {
	switch s.Unit {
	case 'h':
		return from.Add(time.Duration(s.N) * time.Hour)
	case 'm':
		return from.Add(time.Duration(s.N) * time.Minute)
	}
	days := s.N
	if s.Unit == 'w' {
		days *= 7
	}
	f := from.In(loc)
	t := time.Date(f.Year(), f.Month(), f.Day(), s.Hour, s.Minute, 0, 0, loc)
	for !t.After(from) {
		t = time.Date(t.Year(), t.Month(), t.Day()+days, s.Hour, s.Minute, 0, 0, loc)
	}
	return t
}

// LoadTemplates reads task templates (*.json) from dir; unreadable or invalid files are skipped.
func LoadTemplates(dir string) []Task {
	paths, _ := filepath.Glob(filepath.Join(dir, "*.json"))
	var out []Task
	for _, p := range paths {
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var t Task
		if json.Unmarshal(b, &t) != nil || validate(t) != nil {
			continue
		}
		if t.Schedule != "" {
			if _, err := ParseSchedule(t.Schedule); err != nil {
				continue
			}
		}
		out = append(out, t)
	}
	return out
}
