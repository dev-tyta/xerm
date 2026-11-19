package main

import (
	"bytes"
	"errors"
	"strings"
	"testing"
)

type fakeFocus struct {
	running bool
	calls   []string
	err     error
}

func (f *fakeFocus) Activate(agent string) error {
	f.calls = append(f.calls, "activate:"+agent)
	if !f.running {
		return errors.New("name has no owner")
	}
	return nil
}

func (f *fakeFocus) Exec(agent string) error {
	f.calls = append(f.calls, "exec:"+agent)
	return f.err
}

func TestFocusActivatesRunningWindow(t *testing.T) {
	f := &fakeFocus{running: true}
	if code := focusWith(f, []string{"--agent", "abc"}, &bytes.Buffer{}, &bytes.Buffer{}); code != 0 {
		t.Fatalf("code = %d", code)
	}
	if len(f.calls) != 1 || f.calls[0] != "activate:abc" {
		t.Fatalf("calls = %v", f.calls)
	}
}

func TestFocusExecsUIWhenNotRunning(t *testing.T) {
	f := &fakeFocus{running: false}
	if code := focusWith(f, nil, &bytes.Buffer{}, &bytes.Buffer{}); code != 0 {
		t.Fatalf("code = %d", code)
	}
	if len(f.calls) != 2 || f.calls[1] != "exec:" {
		t.Fatalf("calls = %v", f.calls)
	}
}

func TestFocusReportsWhenUIMissing(t *testing.T) {
	f := &fakeFocus{err: errors.New("executable file not found")}
	var errw bytes.Buffer
	if code := focusWith(f, nil, &bytes.Buffer{}, &errw); code == 0 || !strings.Contains(errw.String(), "xerm-ui") {
		t.Fatalf("code=%d err=%q", code, errw.String())
	}
}

func TestFocusRejectsUnsafeAgentID(t *testing.T) {
	f := &fakeFocus{running: true}
	if code := focusWith(f, []string{"--agent", "x'>]; rm"}, &bytes.Buffer{}, &bytes.Buffer{}); code == 0 || len(f.calls) != 0 {
		t.Fatalf("code=%d calls=%v", code, f.calls)
	}
}
