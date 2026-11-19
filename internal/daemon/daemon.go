// Package daemon runs the scan loop and serves the current state to the socket server.
package daemon

import (
	"bytes"
	"context"
	"encoding/json"
	"sync"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/session"
	"xerm/internal/store"
	"xerm/internal/sysmon"
)

// Daemon implements ipc.Source.
type Daemon struct {
	Store *store.Store
	Sys   *sysmon.Sampler
	Hours float64
	// OnScan, when set, is called after every scan with the fresh views (used for notifications).
	OnScan func(now time.Time, views []session.View)

	mu    sync.Mutex
	reply ipc.Reply
	ver   uint64
	sig   []byte
}

// Snapshot returns the latest reply and its version.
func (d *Daemon) Snapshot() (ipc.Reply, uint64) {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.reply, d.ver
}

// Tick scans once. When withSys is true it also samples the system.
func (d *Daemon) Tick(now time.Time, withSys bool) {
	hours := d.Hours
	if hours == 0 {
		hours = 12
	}
	views := d.Store.Scan(now, hours)
	if d.OnScan != nil {
		d.OnScan(now, views)
	}
	d.mu.Lock()
	rep := ipc.Reply{TS: float64(now.UnixNano()) / 1e9, Counts: ipc.CountsOf(views), Sessions: views, Sys: d.reply.Sys}
	if withSys && d.Sys != nil {
		s := d.Sys.Sample()
		rep.Sys = &s
	}
	d.reply = rep
	// Version changes only when the content (not the timestamp) changes.
	sigRep := rep
	sigRep.TS = 0
	if sigRep.Sys != nil {
		c := *sigRep.Sys
		c.TS = 0
		sigRep.Sys = &c
	}
	b, _ := json.Marshal(sigRep)
	if !bytes.Equal(b, d.sig) {
		d.sig = b
		d.ver++
	}
	d.mu.Unlock()
}

// Run ticks every 3 s (system sample every 4 s) until ctx is cancelled.
func (d *Daemon) Run(ctx context.Context) {
	if d.Sys != nil {
		d.Sys.Sample() // prime CPU counters
	}
	var lastSys time.Time
	d.Tick(time.Now(), true)
	lastSys = time.Now()
	t := time.NewTicker(3 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case now := <-t.C:
			withSys := now.Sub(lastSys) >= 4*time.Second
			if withSys {
				lastSys = now
			}
			d.Tick(now, withSys)
		}
	}
}
