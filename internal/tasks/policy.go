package tasks

import "time"

// DefaultAgentMB is the RAM assumed for one agent when a task does not say.
const DefaultAgentMB = 500

// Policy decides when a queued task may start on its own. The default ("ask") never does: every start
// is an explicit approval by the user.
type Policy struct {
	Mode      string // "ask" (default) or "within_hours"
	StartHour int    // inclusive, 0-23
	EndHour   int    // exclusive, 1-24; EndHour < StartHour means an overnight window
	Loc       *time.Location
}

// DepsReady reports whether every dependency exists and is done.
func DepsReady(t Task, all []Task) bool {
	for _, d := range t.DependsOn {
		ok := false
		for _, o := range all {
			if o.ID == d && o.State == Done {
				ok = true
			}
		}
		if !ok {
			return false
		}
	}
	return true
}

// Location is the policy's time zone (local time when unset).
func (p Policy) Location() *time.Location {
	if p.Loc == nil {
		return time.Local
	}
	return p.Loc
}

func (p Policy) inWindow(now time.Time) bool {
	loc := p.Loc
	if loc == nil {
		loc = time.Local
	}
	h := now.In(loc).Hour()
	if p.StartHour <= p.EndHour {
		return h >= p.StartHour && h < p.EndHour
	}
	return h >= p.StartHour || h < p.EndHour
}

// AutoStart reports whether t may start without asking, and why not when it may not.
func (p Policy) AutoStart(t Task, all []Task, now time.Time) (bool, string) {
	if t.State != Queued {
		return false, "not queued"
	}
	if p.Mode != "within_hours" {
		return false, "waiting for your approval"
	}
	if !p.inWindow(now) {
		return false, "outside your working hours"
	}
	if !DepsReady(t, all) {
		return false, "waiting for a task it depends on"
	}
	return true, ""
}

// Capacity is how many more agents of perAgentMB fit while keeping floorMB free.
func Capacity(freeMB, perAgentMB, floorMB int) int {
	if perAgentMB <= 0 {
		perAgentMB = DefaultAgentMB
	}
	if freeMB <= floorMB {
		return 0
	}
	return (freeMB - floorMB) / perAgentMB
}
