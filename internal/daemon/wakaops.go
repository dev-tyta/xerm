package daemon

import (
	"encoding/json"
	"errors"
	"time"

	"xerm/internal/waka"
)

func (d *Daemon) wakaClient() *waka.Client {
	d.wakaMu.RLock()
	defer d.wakaMu.RUnlock()
	return d.Waka
}

// ReloadWaka rebuilds the WakaTime client from the stored credentials (nil when there are none).
func (d *Daemon) ReloadWaka() {
	c := waka.LoadCreds(d.WakaCredsPath, d.WakaCfgPath)
	d.wakaMu.Lock()
	defer d.wakaMu.Unlock()
	d.lbAt, d.lbCache = time.Time{}, nil
	if c.APIKey == "" && c.Token == "" {
		d.Waka = nil
		return
	}
	d.Waka = &waka.Client{Base: d.WakaBase, Key: c.APIKey, Token: c.Token, Now: time.Now}
}

func (d *Daemon) wakaOp(op string, raw json.RawMessage) (any, error) {
	if op == "waka.set" {
		var in waka.Creds
		if err := json.Unmarshal(raw, &in); err != nil {
			return nil, errors.New("bad arguments")
		}
		cur := waka.LoadCreds(d.WakaCredsPath, "")
		if in.APIKey != "" {
			cur.APIKey = in.APIKey
		}
		if in.Token != "" {
			cur.Token = in.Token
		}
		if err := waka.SaveCreds(d.WakaCredsPath, cur); err != nil {
			return nil, err
		}
		d.ReloadWaka()
	}
	c := waka.LoadCreds(d.WakaCredsPath, d.WakaCfgPath)
	return map[string]bool{"has_key": c.APIKey != "", "has_token": c.Token != ""}, nil
}

// leaderboard returns the user's private leaderboards with rows, cached for 15 minutes.
func (d *Daemon) leaderboard() (any, error) {
	c := d.wakaClient()
	if c == nil || c.Token == "" {
		return map[string]any{"needs_token": true}, nil
	}
	d.wakaMu.Lock()
	if d.lbCache != nil && time.Since(d.lbAt) < 15*time.Minute {
		out := d.lbCache
		d.wakaMu.Unlock()
		return out, nil
	}
	d.wakaMu.Unlock()
	boards, err := c.Leaderboards()
	if err != nil {
		return map[string]any{"error": err.Error()}, nil
	}
	type full struct {
		waka.Board
		Rows []waka.Row `json:"rows"`
	}
	out := []full{}
	for _, b := range boards {
		rows, err := c.Leaderboard(b.ID)
		if err != nil {
			return map[string]any{"error": err.Error()}, nil
		}
		out = append(out, full{b, rows})
	}
	res := map[string]any{"needs_token": false, "boards": out}
	d.wakaMu.Lock()
	d.lbCache, d.lbAt = res, time.Now()
	d.wakaMu.Unlock()
	return res, nil
}
