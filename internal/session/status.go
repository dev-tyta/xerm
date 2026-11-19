package session

const (
	// WaitAfter: a pending tool call this old means the agent is waiting on the user (or a long task).
	WaitAfter = 20.0
	// ThinkAfter: a working turn silent this long is treated as waiting.
	ThinkAfter = 120.0
)

// StatusOf classifies a session at time now (unix seconds). Rules mirror the Python reference tracker.
func StatusOf(s *Session, now float64) Status {
	if p := s.Pending; p != nil {
		ts := p.TS
		if ts == 0 {
			ts = s.LastTS
		}
		run := now - ts
		if run < 0 {
			run = 0
		}
		if run < WaitAfter {
			return Working
		}
		return Waiting
	}
	switch s.Turn {
	case "done":
		return Done
	case "working":
		age := now - s.LastTS
		if s.LastTS == 0 {
			age = 1e12
		}
		if age < 0 {
			age = 0
		}
		if age < ThinkAfter {
			return Working
		}
		return Waiting
	}
	return Idle
}
