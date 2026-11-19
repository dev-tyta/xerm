package style

import (
	"strings"
	"testing"
)

func TestApplyAddsTheStyleToSessionsOnly(t *testing.T) {
	got := Apply([]string{"--resume", "abc"})
	if len(got) != 4 || got[0] != "--append-system-prompt" || got[2] != "--resume" {
		t.Fatalf("got %v", got)
	}
	for _, w := range []string{"Caveman ultra", "Ponytail ultra"} {
		if !strings.Contains(got[1], w) {
			t.Fatalf("prompt lacks %q", w)
		}
	}
	for _, a := range [][]string{{"mcp", "list"}, {"--version"}, {"doctor"}, {"--append-system-prompt", "mine"}, {"--system-prompt", "x"}} {
		if g := Apply(a); len(g) != len(a) {
			t.Fatalf("style added to %v: %v", a, g)
		}
	}
	if g := Apply(nil); len(g) != 2 {
		t.Fatalf("a bare claude gets the style: %v", g)
	}
}

func TestStyleCanBeSwitchedOff(t *testing.T) {
	t.Setenv("XERM_STYLE", "off")
	if g := Apply([]string{"x"}); len(g) != 1 {
		t.Fatalf("got %v", g)
	}
}

func TestSavedChoiceTurnsTheStyleOffAndOn(t *testing.T) {
	t.Setenv("XERM_DATA", t.TempDir())
	if !Enabled() {
		t.Fatal("default must be on")
	}
	if err := SetEnabled(false); err != nil {
		t.Fatal(err)
	}
	if Enabled() || len(Apply([]string{"x"})) != 1 {
		t.Fatal("saved off was ignored")
	}
	SetEnabled(true)
	if !Enabled() {
		t.Fatal("saved on was ignored")
	}
}
