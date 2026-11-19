package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
)

// NotifyCfg says which desktop notifications xerm sends.
type NotifyCfg struct {
	NeedsYou bool `json:"needs_you"` // an agent is waiting for you
	Done     bool `json:"done"`      // an agent finished its task
}

// NotifyConfig reads the saved choice. With no saved choice both are on, unless the older XERM_NOTIFY=0
// switch is set.
func (d *Daemon) NotifyConfig() NotifyCfg {
	if b, err := os.ReadFile(d.NotifyPath); err == nil {
		var c NotifyCfg
		if json.Unmarshal(b, &c) == nil {
			return c
		}
	}
	if os.Getenv("XERM_NOTIFY") == "0" {
		return NotifyCfg{}
	}
	return NotifyCfg{NeedsYou: true, Done: true}
}

func (d *Daemon) notifyOp(raw json.RawMessage) (any, error) {
	var a struct {
		NeedsYou *bool `json:"needs_you"`
		Done     *bool `json:"done"`
	}
	if len(raw) > 0 && string(raw) != "null" && json.Unmarshal(raw, &a) != nil {
		return nil, errors.New("bad arguments")
	}
	c := d.NotifyConfig()
	if a.NeedsYou != nil || a.Done != nil {
		if a.NeedsYou != nil {
			c.NeedsYou = *a.NeedsYou
		}
		if a.Done != nil {
			c.Done = *a.Done
		}
		if d.NotifyPath == "" {
			return nil, errors.New("settings are not enabled")
		}
		if err := os.MkdirAll(filepath.Dir(d.NotifyPath), 0o700); err != nil {
			return nil, err
		}
		b, _ := json.Marshal(c)
		if err := os.WriteFile(d.NotifyPath, b, 0o600); err != nil {
			return nil, err
		}
	}
	return c, nil
}
