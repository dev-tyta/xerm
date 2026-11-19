package main

import (
	"bytes"
	"context"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/ipc"
)

type staticSrc struct{ r ipc.Reply }

func (s staticSrc) Snapshot() (ipc.Reply, uint64) { return s.r, 1 }

func TestStatusShortFormat(t *testing.T) {
	p := filepath.Join(t.TempDir(), "x.sock")
	t.Setenv("XERM_SOCKET", p)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() {
		_ = ipc.Serve(ctx, p, staticSrc{ipc.Reply{Counts: ipc.Counts{Working: 1, Waiting: 2, Done: 3}}})
	}()
	var out, errw bytes.Buffer
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		out.Reset()
		errw.Reset()
		if code := run([]string{"status", "--short"}, &out, &errw); code == 0 {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if got := strings.TrimSpace(out.String()); got != "Agents ▶1 ⚠2 ✔3" {
		t.Fatalf("out = %q err = %q", got, errw.String())
	}
}

func TestStatusWhenDaemonDownExits1WithMessage(t *testing.T) {
	t.Setenv("XERM_SOCKET", filepath.Join(t.TempDir(), "nope.sock"))
	var out, errw bytes.Buffer
	if code := run([]string{"status"}, &out, &errw); code != 1 {
		t.Fatalf("code = %d", code)
	}
	if !strings.Contains(errw.String(), "not running") {
		t.Fatalf("stderr = %q", errw.String())
	}
}

func TestStatusShortWhenDaemonDown(t *testing.T) {
	t.Setenv("XERM_SOCKET", filepath.Join(t.TempDir(), "nope.sock"))
	var out, errw bytes.Buffer
	run([]string{"status", "--short"}, &out, &errw)
	if got := strings.TrimSpace(out.String()); got != "xerm not running" {
		t.Fatalf("out = %q", got)
	}
}
