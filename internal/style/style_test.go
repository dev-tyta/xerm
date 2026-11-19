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
