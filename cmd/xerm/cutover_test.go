package main

import (
	"bytes"
	"strings"
	"testing"
	"time"

	"xerm/internal/cutover"
)

func fakeEnv(t *testing.T) (cutover.Env, *[]string) {
	var calls []string
	home := t.TempDir()
	e := cutover.Env{Home: home, Prefix: home + "/.local", Now: time.Now,
		Run: func(name string, args ...string) (string, error) {
			calls = append(calls, name+" "+strings.Join(args, " "))
			return "inactive", nil
		}}
	return e, &calls
}

func probes() cutover.Probes {
	return cutover.Probes{Status: func() ([3]int, time.Duration, error) { return [3]int{}, 0, nil },
		Focus:  func() (time.Duration, bool, error) { return 0, false, nil },
		Lookup: func(string) bool { return true },
		Usage:  func(string) (int, float64, bool) { return 10, 0, true }}
}

func TestCutoverRejectsBadFlagsAndAsksBeforeApplying(t *testing.T) {
	e, calls := fakeEnv(t)
	var out, errw bytes.Buffer
	if code := cutoverWith(e, probes(), []string{"--nonsense"}, &out, &errw); code != 2 {
		t.Fatalf("code=%d", code)
	}
	if code := cutoverWith(e, probes(), []string{"--check", "--apply"}, &out, &errw); code != 2 {
		t.Fatalf("code=%d", code)
	}
	stdin = strings.NewReader("n\n")
	out.Reset()
	if code := cutoverWith(e, probes(), []string{"--apply"}, &out, &errw); code != 1 || !strings.Contains(out.String(), "Nothing changed") {
		t.Fatalf("code=%d out=%s", code, out.String())
	}
	if len(*calls) != 0 {
		t.Fatalf("declining still ran commands: %v", *calls)
	}
}

func TestCutoverCheckPrintsEachLineAndFailsWhenAnythingFails(t *testing.T) {
	e, _ := fakeEnv(t)
	var out, errw bytes.Buffer
	code := cutoverWith(e, probes(), []string{"--check"}, &out, &errw)
	if code != 1 || !strings.Contains(out.String(), "FAIL  Status bar") || !strings.Contains(out.String(), "check(s) failed") {
		t.Fatalf("code=%d out=%s", code, out.String())
	}
}

func TestCutoverRollbackWithoutApplyFails(t *testing.T) {
	e, _ := fakeEnv(t)
	var out, errw bytes.Buffer
	if code := cutoverWith(e, probes(), []string{"--rollback"}, &out, &errw); code != 1 || !strings.Contains(errw.String(), "nothing to roll back") {
		t.Fatalf("code=%d err=%s", code, errw.String())
	}
}

func TestPanelCommandRejectsBadUsage(t *testing.T) {
	var out, errw bytes.Buffer
	if code := panelCmd([]string{"nonsense"}, &out, &errw); code != 2 {
		t.Fatalf("code=%d", code)
	}
}
