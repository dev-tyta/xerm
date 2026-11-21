package daemon

import "xerm/internal/session"

// dropResumedFrom hides a session that a running one was resumed from: Claude continues a resumed conversation under a new id, so the old
// session is the same conversation and listing both shows two xerm agents on the Board.
func (d *Daemon) dropResumedFrom(views []session.View) []session.View {
	if d.Panes == nil {
		return views
	}
	forks := d.Panes.Forks()
	if len(forks) == 0 {
		return views
	}
	live := map[string]bool{}
	for _, v := range views {
		if v.Live {
			live[v.SID] = true
		}
	}
	out := views[:0:0]
	for _, v := range views {
		if next, ok := forks[v.SID]; ok && next != v.SID && live[next] && !v.Live {
			continue
		}
		out = append(out, v)
	}
	return out
}
