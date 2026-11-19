package daemon

import (
	"encoding/json"
	"errors"
	"time"

	"xerm/internal/hours"
	"xerm/internal/session"
	"xerm/internal/waka"
)

func (d *Daemon) hoursSettings() hours.Settings { return hours.LoadSettings(d.HoursPath) }

func (d *Daemon) hoursTick(now time.Time, views []session.View) {
	if d.HoursStore == nil {
		return
	}
	d.HoursStore.Record(now, views)
	if d.Idle != nil {
		d.HoursStore.RecordHands(now, d.Idle)
	}
	if d.Waka != nil && d.hoursSettings().WakaPush {
		var beats []waka.Beat
		for _, v := range views {
			if v.Status == session.Working {
				beats = append(beats, waka.Beat{Project: v.CWD, Agent: v.Agent, At: now})
			}
		}
		_, _ = d.Waka.Push(true, beats)
	}
}

func (d *Daemon) hoursOp(op string, raw json.RawMessage) (any, error) {
	if d.HoursStore == nil {
		return nil, errors.New("hours are not enabled")
	}
	set := d.hoursSettings()
	switch op {
	case "hours.week", "hours.today":
		out := map[string]any{"week": d.HoursStore.Week(time.Now(), set.Location(), set), "settings": set, "waka": nil}
		if d.Waka != nil {
			if days, err := d.Waka.Summaries(7); err == nil {
				out["waka"] = days
			}
		}
		return out, nil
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
