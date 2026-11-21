package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"time"

	"xerm/internal/phoneweb"
	"xerm/internal/session"
)

// PhoneConfig is the saved choice for the phone page.
type PhoneConfig struct {
	Enabled bool `json:"enabled"`
	Port    int  `json:"port"`
}

// Views lets the phone page read the agents.
func (d *Daemon) Views() []session.View { return d.views() }

func (d *Daemon) phoneConfig() PhoneConfig {
	c := PhoneConfig{Port: 8787}
	if b, err := os.ReadFile(d.PhoneCfgPath); err == nil {
		json.Unmarshal(b, &c)
	}
	if c.Port < 1024 || c.Port > 65535 {
		c.Port = 8787
	}
	return c
}

// StartPhoneWeb starts the phone page when it was left on.
func (d *Daemon) StartPhoneWeb() error {
	c := d.phoneConfig()
	if d.PhoneWeb == nil || !c.Enabled {
		return nil
	}
	d.PhoneWeb.Port = c.Port
	d.watchOnce.Do(func() { go d.watchPhoneAddrs() })
	return d.PhoneWeb.Start(phoneweb.Addrs(c.Port))
}

// watchPhoneAddrs notices when the private address appears or changes (Tailscale started after the daemon, or reconnected)
// and moves the listeners there, so the phone page works without restarting anything.
func (d *Daemon) watchPhoneAddrs() {
	for range time.Tick(20 * time.Second) {
		c := d.phoneConfig()
		if !c.Enabled {
			continue
		}
		want := phoneweb.Addrs(c.Port)
		if !sameSet(want, d.PhoneWeb.Listening()) {
			d.PhoneWeb.Start(want)
		}
	}
}

func sameSet(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	m := map[string]bool{}
	for _, x := range a {
		m[x] = true
	}
	for _, x := range b {
		if !m[x] {
			return false
		}
	}
	return true
}

func (d *Daemon) phoneOp(op string, raw json.RawMessage) (any, error) {
	if d.PhoneWeb == nil {
		return nil, errors.New("the phone page is not available")
	}
	c := d.phoneConfig()
	switch op {
	case "phone.status":
		return map[string]any{"enabled": c.Enabled, "running": d.PhoneWeb.Running(), "port": c.Port, "addrs": d.PhoneWeb.Listening(), "paired": d.PhoneWeb.Paired()}, nil
	case "phone.web":
		var a struct {
			On   bool `json:"on"`
			Port int  `json:"port"`
		}
		if err := json.Unmarshal(raw, &a); err != nil {
			return nil, errors.New("bad arguments")
		}
		c.Enabled = a.On
		if a.Port != 0 {
			c.Port = a.Port
		}
		b, _ := json.Marshal(c)
		if err := os.WriteFile(d.PhoneCfgPath, b, 0o600); err != nil {
			return nil, err
		}
		if !a.On {
			d.PhoneWeb.Stop()
			return map[string]any{"running": false}, nil
		}
		if err := d.StartPhoneWeb(); err != nil {
			return nil, err
		}
		return map[string]any{"running": d.PhoneWeb.Running(), "addrs": phoneweb.Addrs(c.Port)}, nil
	case "phone.pair":
		if !d.PhoneWeb.Running() {
			return nil, errors.New("turn the phone page on first: xerm phone web on")
		}
		code, exp := d.PhoneWeb.NewPairCode()
		return map[string]any{"code": code, "expires": exp.Unix(), "addrs": phoneweb.Addrs(c.Port)}, nil
	case "phone.revoke":
		return map[string]int{"revoked": d.PhoneWeb.Revoke()}, nil
	}
	return nil, errors.New("unknown op")
}
