package ipc

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"xerm/internal/session"
)

type fakeSrc struct {
	mu    sync.Mutex
	reply Reply
	ver   uint64
}

func (f *fakeSrc) Snapshot() (Reply, uint64) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.reply, f.ver
}

func (f *fakeSrc) set(r Reply) {
	f.mu.Lock()
	f.reply = r
	f.ver++
	f.mu.Unlock()
}

func sockPath(t *testing.T) string { return filepath.Join(t.TempDir(), "x.sock") }

func start(t *testing.T, path string, src Source) context.CancelFunc {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	go func() { _ = Serve(ctx, path, src) }()
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if c, err := net.Dial("unix", path); err == nil {
			c.Close()
			return cancel
		}
		time.Sleep(5 * time.Millisecond)
	}
	cancel()
	t.Fatal("server did not start")
	return nil
}

func TestServeStatusRoundTrip(t *testing.T) {
	src := &fakeSrc{}
	src.set(Reply{Counts: Counts{Working: 1, Waiting: 2}, Sessions: []session.View{{Project: "clipxt", Status: session.Waiting}}})
	p := sockPath(t)
	defer start(t, p, src)()
	c, err := Dial(p)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	r, err := c.Status()
	if err != nil {
		t.Fatal(err)
	}
	if r.Counts.Working != 1 || r.Counts.Waiting != 2 || len(r.Sessions) != 1 || r.Sessions[0].Project != "clipxt" {
		t.Fatalf("reply = %+v", r)
	}
}

func TestSubscribeSendsOnChangeOnly(t *testing.T) {
	old := MinInterval
	MinInterval = 20 * time.Millisecond
	defer func() { MinInterval = old }()
	src := &fakeSrc{}
	src.set(Reply{Counts: Counts{Working: 1}})
	p := sockPath(t)
	defer start(t, p, src)()
	c, _ := Dial(p)
	defer c.Close()
	ch, err := c.Subscribe()
	if err != nil {
		t.Fatal(err)
	}
	if r := <-ch; r.Counts.Working != 1 {
		t.Fatalf("first reply = %+v", r)
	}
	select {
	case r := <-ch:
		t.Fatalf("unexpected reply without change: %+v", r)
	case <-time.After(250 * time.Millisecond):
	}
	src.set(Reply{Counts: Counts{Working: 5}})
	select {
	case r := <-ch:
		if r.Counts.Working != 5 {
			t.Fatalf("reply = %+v", r)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("no reply after change")
	}
}

func TestStaleSocketReplaced(t *testing.T) {
	p := sockPath(t)
	l, err := net.Listen("unix", p)
	if err != nil {
		t.Fatal(err)
	}
	l.(*net.UnixListener).SetUnlinkOnClose(false)
	l.Close() // leaves a stale socket file behind, like a crashed daemon
	if _, err := os.Stat(p); err != nil {
		t.Fatal("stale file missing")
	}
	src := &fakeSrc{}
	defer start(t, p, src)()
}

func TestLiveSocketRefused(t *testing.T) {
	p := sockPath(t)
	defer start(t, p, &fakeSrc{})()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	if err := Serve(ctx, p, &fakeSrc{}); err != ErrInUse {
		t.Fatalf("err = %v, want ErrInUse", err)
	}
}

func TestSocketIsPrivate(t *testing.T) {
	p := sockPath(t)
	defer start(t, p, &fakeSrc{})()
	fi, err := os.Stat(p)
	if err != nil {
		t.Fatal(err)
	}
	if fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode().Perm())
	}
}

type handlerSrc struct{ fakeSrc }

func (h *handlerSrc) Handle(op string, args json.RawMessage) (any, error) {
	if op == "echo" {
		return map[string]string{"got": string(args)}, nil
	}
	return nil, errors.New("boom")
}

func TestHandlerOpRoundTrip(t *testing.T) {
	p := sockPath(t)
	defer start(t, p, &handlerSrc{})()
	c, _ := Dial(p)
	defer c.Close()
	raw, err := c.Call("echo", map[string]int{"n": 1})
	if err != nil || !strings.Contains(string(raw), `"got"`) {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
	if _, err := c.Call("explode", nil); err == nil || !strings.Contains(err.Error(), "boom") {
		t.Fatalf("err = %v", err)
	}
}

func TestUnknownOpWithoutHandlerIsAnError(t *testing.T) {
	p := sockPath(t)
	defer start(t, p, &fakeSrc{})()
	c, _ := Dial(p)
	defer c.Close()
	if _, err := c.Call("anything", nil); err == nil {
		t.Fatal("expected error")
	}
}

type panicSrc struct{ fakeSrc }

func (p *panicSrc) Handle(op string, args json.RawMessage) (any, error) {
	if op == "boom" {
		var m map[string]int
		m["x"] = 1 // nil map write: a real runtime panic
	}
	return "ok", nil
}

func TestAPanickingHandlerDoesNotKillTheDaemon(t *testing.T) { // review I1
	p := sockPath(t)
	defer start(t, p, &panicSrc{})()
	c, _ := Dial(p)
	defer c.Close()
	if _, err := c.Call("boom", nil); err == nil || !strings.Contains(err.Error(), "internal error") {
		t.Fatalf("err = %v", err)
	}
	c2, err := Dial(p) // the server must still be there
	if err != nil {
		t.Fatalf("daemon died: %v", err)
	}
	defer c2.Close()
	if raw, err := c2.Call("anything", nil); err != nil || !strings.Contains(string(raw), "ok") {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
}
