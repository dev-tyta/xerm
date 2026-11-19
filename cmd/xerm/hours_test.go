package main

import (
	"strings"
	"testing"

	"xerm/internal/hours"
)

func TestFormatWeek(t *testing.T) {
	w := hours.Week{Start: "2026-11-16", AgentMinutes: 80, OutsideMinutes: 20, HandsMinutes: 30, Projects: map[string]int{"a": 20, "b": 60}}
	if got := formatWeek(w, "csv"); got != "project,minutes\n\"b\",60\n\"a\",20\n" {
		t.Fatalf("csv = %q", got)
	}
	md := formatWeek(w, "md")
	if !strings.Contains(md, "| b | 1h 00m |") || !strings.Contains(md, "Total 1h 20m, of which 0h 20m outside") {
		t.Fatalf("md = %s", md)
	}
	if !strings.HasPrefix(formatWeek(w, "text"), "Week of 2026-11-16: 1h 20m agent time") {
		t.Fatal("text header")
	}
}
