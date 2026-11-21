package daemon

import (
	"encoding/json"
	"errors"
	"time"

	"xerm/internal/hours"
	"xerm/internal/report"
	"xerm/internal/session"
	"xerm/internal/waka"
)

func (d *Daemon) hoursSettings() hours.Settings { return hours.LoadSettings(d.HoursPath) }

func (d *Daemon) hoursTick(now time.Time, views []session.View) {
	if d.HoursStore == nil {
		return
	}
	d.HoursStore.Record(now, views)
	var working []string
	for _, v := range views {
		if v.Status == session.Working {
			working = append(working, v.Project)
		}
	}
	d.HoursStore.RecordWorking(now, working)
	if d.Idle != nil {
		d.HoursStore.RecordHands(now, d.Idle)
	}
	if wc := d.wakaClient(); wc != nil && d.hoursSettings().WakaPush {
		var beats []waka.Beat
		for _, v := range views {
			if v.Status == session.Working {
				beats = append(beats, waka.Beat{Project: v.CWD, Agent: v.Agent, At: now})
			}
		}
		if d.wakaBusy.CompareAndSwap(false, true) { // never block the scan loop on the network
			go func() { defer d.wakaBusy.Store(false); _, _ = wc.Push(true, beats) }()
		}
	}
}

func (d *Daemon) hoursOp(op string, raw json.RawMessage) (any, error) {
	if op == "hours.leaderboard" {
		return d.leaderboard()
	}
	if op == "waka.status" || op == "waka.set" {
		return d.wakaOp(op, raw)
	}
	if d.HoursStore == nil {
		return nil, errors.New("hours are not enabled")
	}
	set := d.hoursSettings()
	switch op {
	case "hours.week", "hours.today":
		now := time.Now()
		loc := set.Location()
		week := d.HoursStore.Week(now, loc, set)
		out := map[string]any{"week": week, "settings": set, "waka": nil, "today": d.todayIntervals(now, loc, week), "hands": d.HoursStore.HandsIntervals(dayStart(now, loc), dayStart(now, loc).AddDate(0, 0, 1))}
		if wc := d.wakaClient(); wc != nil && wc.Key != "" {
			if days, err := wc.Summaries(7); err == nil {
				out["waka"] = days
			}
		}
		return out, nil
	case "report.get":
		var a struct {
			Period string `json:"period"`
			Date   string `json:"date"`
		}
		if len(raw) > 0 && string(raw) != "null" && json.Unmarshal(raw, &a) != nil {
			return nil, errors.New("bad arguments")
		}
		loc := set.Location()
		day := time.Now()
		if a.Date != "" {
			dd, err := time.ParseInLocation("2006-01-02", a.Date, loc)
			if err != nil {
				return nil, errors.New("date must look like 2026-11-19")
			}
			day = dd
		}
		if a.Period != "" && a.Period != "day" && a.Period != "week" {
			return nil, errors.New("period must be day or week")
		}
		// the week containing the requested day, not always this week
		in := report.Input{Loc: loc, Now: time.Now(), Week: d.HoursStore.Week(day, loc, set), Views: d.views()}
		if a.Period == "week" {
			return map[string]string{"markdown": report.Weekly(in)}, nil
		}
		return map[string]string{"markdown": report.Daily(day, in)}, nil
	case "hours.settings":
		if len(raw) > 0 && string(raw) != "null" {
			if err := json.Unmarshal(raw, &set); err != nil {
				return nil, errors.New("bad arguments")
			}
			if err := hours.SaveSettings(d.HoursPath, set); err != nil {
				return nil, err
			}
		}
		return set, nil
	}
	return nil, errors.New("unknown op")
}

func dayStart(now time.Time, loc *time.Location) time.Time {
	n := now.In(loc)
	return time.Date(n.Year(), n.Month(), n.Day(), 0, 0, 0, 0, loc)
}

// todayIntervals returns, per project, today's [start,end] pairs in minutes since local midnight.
func (d *Daemon) todayIntervals(now time.Time, loc *time.Location, week hours.Week) map[string][][2]int {
	from := dayStart(now, loc)
	out := map[string][][2]int{}
	for p := range week.Projects {
		if iv := d.HoursStore.ProjectClockIntervals(p, from, from.AddDate(0, 0, 1)); len(iv) > 0 { // a project with none is left out: a nil list would reach clients as JSON null
			out[p] = iv
		}
	}
	return out
}
