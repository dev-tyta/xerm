package daemon

import (
	"encoding/json"
	"errors"
	"time"

	"xerm/internal/accounts"
	"xerm/internal/hours"
	"xerm/internal/style"
)

// settingsOp serves settings.get (everything the settings window shows, in one reply) and style.setting.
func (d *Daemon) settingsOp(op string, raw json.RawMessage) (any, error) {
	if op == "style.setting" {
		var a struct {
			Enabled *bool `json:"enabled"`
		}
		if len(raw) > 0 && string(raw) != "null" && json.Unmarshal(raw, &a) != nil {
			return nil, errors.New("bad arguments")
		}
		if a.Enabled != nil {
			if err := style.SetEnabled(*a.Enabled); err != nil {
				return nil, err
			}
		}
		return map[string]bool{"enabled": style.Enabled()}, nil
	}
	out := map[string]any{"notify": d.NotifyConfig(), "reap_minutes": d.reapMinutes(), "style": style.Enabled(),
		"bulk": d.Approvals != nil && d.Approvals.BulkAllowed(), "hours": hours.LoadSettings(d.HoursPath)}
	if d.Accounts != nil {
		a, _ := d.Accounts.ByID(d.Accounts.Active())
		st := accounts.Check(a, time.Now())
		out["profile"] = map[string]any{"account": a.Name, "signed_in": st.SignedIn, "reason": st.Reason, "profile": d.Accounts.Profile(a)}
	}
	if wc := d.wakaClient(); wc != nil {
		out["waka"] = wc.Key != "" || wc.Token != ""
	} else {
		out["waka"] = false
	}
	return out, nil
}
