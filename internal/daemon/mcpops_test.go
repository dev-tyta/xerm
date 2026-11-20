package daemon

import (
	"strings"
	"testing"
)

func TestMCPBoardCountsCallsAndFlagsWhatIsWrong(t *testing.T) {
	d, _, _ := accountDaemon(t)
	raw, _ := call(t, d, "mcp.status", nil)
	if !strings.Contains(string(raw), "no agent has used the xerm tools") {
		t.Fatalf("a silent board must say so: %s", raw)
	}
	log := func(tool string, ok bool, ms int, err string) {
		if _, e := call(t, d, "mcp.log", map[string]any{"tool": tool, "ok": ok, "ms": ms, "err": err, "agent": "opencode", "project": "/p"}); e != nil {
			t.Fatal(e)
		}
	}
	log("recall", true, 10, "")
	log("recall", true, 30, "")
	for i := 0; i < 3; i++ {
		log("list_tasks", false, 5, "the xerm daemon is not running")
	}
	log("made_up_tool", true, 1, "")
	raw, _ = call(t, d, "mcp.status", nil)
	s := string(raw)
	for _, want := range []string{`"name":"recall","description"`, `"calls":2`, `"avg_ms":20`, "list_tasks fails 3 of 3 calls", "a tool xerm does not offer was called: made_up_tool", `"agent":"opencode"`} {
		if !strings.Contains(s, want) {
			t.Errorf("status lacks %q:\n%s", want, s)
		}
	}
	if strings.Contains(s, "no agent has used") {
		t.Fatalf("still says nobody used it: %s", s)
	}
}

func TestMCPLogRejectsGarbageAndKeepsABoundedRing(t *testing.T) {
	d, _, _ := accountDaemon(t)
	if _, err := call(t, d, "mcp.log", map[string]any{"ok": true}); err == nil {
		t.Fatal("a call with no tool name was accepted")
	}
	for i := 0; i < mcpRecent+50; i++ {
		call(t, d, "mcp.log", map[string]any{"tool": "recall", "ok": true, "agent": "a", "project": "/p"})
	}
	if n := len(d.mcp.recent); n != mcpRecent {
		t.Fatalf("ring = %d", n)
	}
}
