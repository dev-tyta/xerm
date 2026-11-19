package daemon

import (
	"xerm/internal/session"
	"xerm/internal/usage"
)

// attachLive copies the status-line tap's per-session numbers (cost, context use) onto the views, so
// the window can show a live strip for every agent.
func (d *Daemon) attachLive(views []session.View) {
	if d.LiveDir == "" {
		return
	}
	by := map[string]usage.Live{}
	for _, l := range usage.ReadLive(d.LiveDir) {
		by[l.SessionID] = l
	}
	for i := range views {
		if l, ok := by[views[i].SID]; ok {
			views[i].ContextPct, views[i].CostUSD = l.ContextPct, l.CostUSD
		}
	}
}
