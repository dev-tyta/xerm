package maint

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestTrimLinesKeepsTheNewestWhenTooBig(t *testing.T) {
	p := filepath.Join(t.TempDir(), "a.jsonl")
	var b strings.Builder
	for i := 0; i < 100; i++ {
		fmt.Fprintf(&b, "{\"n\":%d,\"pad\":\"%s\"}\n", i, strings.Repeat("x", 50))
	}
	os.WriteFile(p, []byte(b.String()), 0o600)
	if err := TrimLines(p, 1000, 10); err != nil {
		t.Fatal(err)
	}
	got, _ := os.ReadFile(p)
	lines := strings.Split(strings.TrimSpace(string(got)), "\n")
	if len(lines) != 10 || !strings.Contains(lines[9], `"n":99`) || !strings.Contains(lines[0], `"n":90`) {
		t.Fatalf("lines = %d first=%q last=%q", len(lines), lines[0], lines[len(lines)-1])
	}
	if fi, _ := os.Stat(p); fi.Mode().Perm() != 0o600 {
		t.Fatal("mode changed")
	}
	small := filepath.Join(t.TempDir(), "s.jsonl")
	os.WriteFile(small, []byte("a\nb\n"), 0o600)
	TrimLines(small, 1000, 1)
	if b, _ := os.ReadFile(small); string(b) != "a\nb\n" {
		t.Fatal("a small file must be left alone")
	}
	if err := TrimLines(filepath.Join(t.TempDir(), "missing"), 10, 1); err != nil {
		t.Fatal("a missing file is not an error")
	}
}

func TestPruneOldRemovesOnlyOldMatchingFiles(t *testing.T) {
	dir := t.TempDir()
	old, fresh, other := filepath.Join(dir, "old.json"), filepath.Join(dir, "fresh.json"), filepath.Join(dir, "old.txt")
	for _, p := range []string{old, fresh, other} {
		os.WriteFile(p, []byte("x"), 0o600)
	}
	past := time.Now().Add(-40 * 24 * time.Hour)
	os.Chtimes(old, past, past)
	os.Chtimes(other, past, past)
	n := PruneOld(filepath.Join(dir, "*.json"), 30*24*time.Hour)
	if n != 1 {
		t.Fatalf("removed %d", n)
	}
	if _, err := os.Stat(old); err == nil {
		t.Fatal("old file kept")
	}
	for _, p := range []string{fresh, other} {
		if _, err := os.Stat(p); err != nil {
			t.Fatalf("%s removed", p)
		}
	}
}

func TestKeepNewestKeepsTheNewestN(t *testing.T) {
	dir := t.TempDir()
	for i := 0; i < 6; i++ {
		p := filepath.Join(dir, fmt.Sprintf("settings.json.bak-xerm-%d", i))
		os.WriteFile(p, []byte("x"), 0o600)
		tm := time.Now().Add(time.Duration(i-10) * time.Hour)
		os.Chtimes(p, tm, tm)
	}
	if n := KeepNewest(filepath.Join(dir, "settings.json.bak-xerm-*"), 3); n != 3 {
		t.Fatalf("removed %d", n)
	}
	left, _ := filepath.Glob(filepath.Join(dir, "*"))
	if len(left) != 3 {
		t.Fatalf("left = %v", left)
	}
	for _, p := range left {
		if strings.HasSuffix(p, "-0") || strings.HasSuffix(p, "-1") || strings.HasSuffix(p, "-2") {
			t.Fatalf("an old backup survived: %s", p)
		}
	}
}
