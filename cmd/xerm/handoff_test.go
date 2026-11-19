package main

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/session"
)

func serveViews(t *testing.T, views ...session.View) {
	t.Helper()
	p := filepath.Join(t.TempDir(), "x.sock")
	t.Setenv("XERM_SOCKET", p)
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)
	go func() { _ = ipc.Serve(ctx, p, staticSrc{ipc.Reply{Sessions: views}}) }()
	for i := 0; i < 200; i++ {
		if c, err := ipc.Dial(p); err == nil {
			c.Close()
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("server not up")
}

func TestHandoffPrintsForProject(t *testing.T) {
	serveViews(t, session.View{SID: "abc123", Project: "clipxt", CWD: t.TempDir(), ResumeCmd: "claude --resume abc123", AgeSec: 5})
	var out, errw bytes.Buffer
	if code := run([]string{"handoff", "clipxt"}, &out, &errw); code != 0 || !strings.Contains(out.String(), "# Handoff: clipxt") {
		t.Fatalf("code=%d out=%q err=%q", code, out.String(), errw.String())
	}
}

func TestHandoffWriteCreatesFileInProject(t *testing.T) {
	dir := t.TempDir()
	serveViews(t, session.View{SID: "abc123", Project: "clipxt", CWD: dir, ResumeCmd: "claude --resume abc123"})
	var out, errw bytes.Buffer
	if code := run([]string{"handoff", "abc1", "--write"}, &out, &errw); code != 0 {
		t.Fatalf("code=%d err=%q", code, errw.String())
	}
	if b, err := os.ReadFile(filepath.Join(dir, "HANDOFF.md")); err != nil || !strings.Contains(string(b), "claude --resume abc123") {
		t.Fatalf("HANDOFF.md: %v %q", err, b)
	}
}

func TestHandoffUnknownTargetExits1(t *testing.T) {
	serveViews(t, session.View{SID: "a", Project: "x", CWD: "/p"})
	var out, errw bytes.Buffer
	if code := run([]string{"handoff", "nope"}, &out, &errw); code != 1 || !strings.Contains(errw.String(), "no session") {
		t.Fatalf("code=%d err=%q", code, errw.String())
	}
}
