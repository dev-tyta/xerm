package daemon

import (
	"path/filepath"
	"time"

	"xerm/internal/session"
	"xerm/internal/usage"
)

// accountOfLive attributes a usage record to a Claude account: by the config folder the status-line tap
// saw, else by the account the session's transcript lives under, else the default account.
func (d *Daemon) accountOfLive(l usage.Live, views []session.View) string {
	def := "Default"
	if d.Accounts != nil {
		list := d.Accounts.List()
		def = list[0].Name
		if l.ConfigDir != "" {
			for _, a := range list {
				if filepath.Clean(a.Dir) == filepath.Clean(l.ConfigDir) {
					return a.Name
				}
			}
			return "" // a folder that is not (or no longer) an account: its numbers are not any account's
		}
	}
	if l.ConfigDir == "" {
		for _, v := range views {
			if v.SID == l.SessionID && v.Account != "" {
				return v.Account
			}
		}
	}
	return def
}

// accountUsage summarizes the limit of every account that has reported usage. Called with d.mu held.
func (d *Daemon) accountUsage(now time.Time, th usage.Thresholds, lives []usage.Live, views []session.View) map[string]*usage.Summary {
	group := map[string][]usage.Live{}
	for _, l := range lives {
		n := d.accountOfLive(l, views)
		if n == "" {
			continue
		}
		group[n] = append(group[n], l)
	}
	if d.acctSamples == nil {
		d.acctSamples = map[string][]usage.Sample{}
	}
	out := map[string]*usage.Summary{}
	cut := now.Add(-sampleWindow).Unix()
	for name, ls := range group {
		newest := ls[0]
		for _, l := range ls[1:] {
			if l.UpdatedAt > newest.UpdatedAt {
				newest = l
			}
		}
		sm := d.acctSamples[name]
		if n := len(sm); n == 0 || now.Unix()-sm[n-1].T >= 60 || sm[n-1].Pct != newest.FiveHourPct {
			sm = append(sm, usage.Sample{T: now.Unix(), Pct: newest.FiveHourPct})
		}
		for len(sm) > 0 && sm[0].T < cut {
			sm = sm[1:]
		}
		d.acctSamples[name] = sm
		s := usage.Summarize(ls, sm, th, now)
		s.Account = name
		out[name] = &s
	}
	return out
}
