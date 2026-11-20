package daemon

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"xerm/internal/ipc"
)

// vpnOp serves vpn.status, vpn.locations, vpn.connect, vpn.disconnect, vpn.add, vpn.remove and vpn.check.
func (d *Daemon) vpnOp(op string, raw json.RawMessage) (any, error) {
	if d.VPN == nil {
		return nil, errors.New("the VPN is not available")
	}
	var a struct {
		ID    string `json:"id"`
		Path  string `json:"path"`
		Token string `json:"token"`
	}
	_ = json.Unmarshal(raw, &a)
	switch op {
	case "vpn.status":
		return d.VPN.Status(), nil
	case "vpn.locations":
		return d.VPN.Locations(), nil
	case "vpn.connect":
		if err := d.VPN.Connect(a.ID); err != nil {
			return nil, err
		}
		return d.VPN.Status(), nil
	case "vpn.disconnect":
		d.VPN.Disconnect()
		return d.VPN.Status(), nil
	case "vpn.add":
		return d.VPN.Add(a.Path)
	case "vpn.remove":
		return map[string]bool{"ok": true}, d.VPN.Remove(a.ID)
	case "vpn.nord":
		ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
		defer cancel()
		n, err := d.VPN.ImportNord(ctx, a.Token)
		if err != nil {
			return nil, err
		}
		return map[string]int{"added": n}, nil
	case "vpn.check":
		ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
		defer cancel()
		return d.VPN.ExitInfo(ctx)
	}
	return nil, errors.New("unknown vpn op")
}

// vpnState is what the window header and the panel show about the VPN: nil while it is off.
func (d *Daemon) vpnState() *ipc.VPNState {
	if d.VPN == nil {
		return nil
	}
	s := d.VPN.Status()
	if s.State != "on" && s.State != "connecting" {
		return nil
	}
	return &ipc.VPNState{State: s.State, Name: s.Name}
}
