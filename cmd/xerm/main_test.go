package main

import (
	"bytes"
	"strings"
	"testing"
)

func TestRunUnknownCommandExits2(t *testing.T) {
	var out, errw bytes.Buffer
	if code := run([]string{"nope"}, &out, &errw); code != 2 {
		t.Fatalf("code = %d, want 2", code)
	}
	if !strings.Contains(errw.String(), "unknown command") {
		t.Fatalf("stderr = %q", errw.String())
	}
}

func TestRunNoArgsPrintsUsage(t *testing.T) {
	var out, errw bytes.Buffer
	if code := run(nil, &out, &errw); code != 0 {
		t.Fatalf("code = %d, want 0", code)
	}
	if !strings.Contains(out.String(), "xerm daemon") {
		t.Fatalf("stdout = %q", out.String())
	}
}
