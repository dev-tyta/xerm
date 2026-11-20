// Package ipc is the Unix-socket protocol between the xerm daemon and its clients
// (CLI, Sublime plugin, window). Messages are newline-delimited JSON.
package ipc

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"xerm/internal/session"
	"xerm/internal/sysmon"
	"xerm/internal/usage"
)

// Counts is the number of sessions in each status.
type Counts struct {
	Working int `json:"working"`
	Waiting int `json:"waiting"`
	Done    int `json:"done"`
	Idle    int `json:"idle"`
}

// Reply is the daemon's answer to "status" and each "subscribe" update.
type Reply struct {
	TS       float64          `json:"ts"`
	Counts   Counts           `json:"counts"`
	Sessions []session.View   `json:"sessions"`
	Sys      *sysmon.Snapshot `json:"sys,omitempty"`
	Usage    *usage.Summary   `json:"usage,omitempty"`
	// AccountUsage is the usage limit of each Claude account, keyed by account name.
	AccountUsage map[string]*usage.Summary `json:"account_usage,omitempty"`
	// VPN is set while the browser's VPN is connecting or connected, so every client can show it.
	VPN *VPNState `json:"vpn,omitempty"`
}

// VPNState is the part of the VPN every screen shows.
type VPNState struct {
	State string `json:"state"` // connecting | on
	Name  string `json:"name"`  // the location
}

// Request is one client message. Op is "status", "subscribe" or "ping".
type Request struct {
	Op   string          `json:"op"`
	Args json.RawMessage `json:"args,omitempty"`
}

// Handler is optionally implemented by a Source to serve extra operations (approve, send, ...).
// Its result is sent as {"result": ...}; an error as {"error": "..."}.
type Handler interface {
	Handle(op string, args json.RawMessage) (any, error)
}

// Source supplies the current reply and a version that changes whenever the reply changes.
type Source interface {
	Snapshot() (Reply, uint64)
}

// MinInterval is the shortest gap between two subscribe updates.
var MinInterval = 2 * time.Second

// ErrInUse means another live daemon already owns the socket.
var ErrInUse = errors.New("socket in use by another xerm daemon")

// DefaultSocket is $XERM_SOCKET, else $XDG_RUNTIME_DIR/xerm.sock, else /tmp/xerm-<uid>.sock.
func DefaultSocket() string {
	if p := os.Getenv("XERM_SOCKET"); p != "" {
		return p
	}
	if d := os.Getenv("XDG_RUNTIME_DIR"); d != "" {
		return filepath.Join(d, "xerm.sock")
	}
	return fmt.Sprintf("/tmp/xerm-%d.sock", os.Getuid())
}

// CountsOf tallies views by status.
func CountsOf(views []session.View) Counts {
	var c Counts
	for _, v := range views {
		switch v.Status {
		case session.Working:
			c.Working++
		case session.Waiting:
			c.Waiting++
		case session.Done:
			c.Done++
		default:
			c.Idle++
		}
	}
	return c
}
