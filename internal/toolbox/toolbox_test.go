package toolbox

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func hookLine(event, name, cmd string, ms, exit int, timedOut bool) string {
	extra := ""
	if timedOut {
		extra = `,"timedOut":true,"timeoutMs":5000`
	}
	return fmt.Sprintf(`{"attachment":{"type":"hook_success","hookName":%q,"hookEvent":%q,"command":%q,"durationMs":%d,"exitCode":%d%s}}`, name, event, cmd, ms, exit, extra)
}

func writeT(t *testing.T, lines ...string) string {
	p := filepath.Join(t.TempDir(), "s.jsonl")
	if err := os.WriteFile(p, []byte(strings.Join(lines, "\n")+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestHooksAreGroupedByCommandWithRunsAndCost(t *testing.T) {
	p := writeT(t,
		hookLine("PostToolUse", "PostToolUse:Edit", `node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/post-edit-format.js"`, 4000, 0, false),
		hookLine("PostToolUse", "PostToolUse:Bash", `node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/post-edit-format.js"`, 6000, 0, false),
		hookLine("PostToolUse", "PostToolUse:Bash", `node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/post-edit-format.js"`, 5000, 1, true),
		hookLine("Stop", "Stop", "bash ~/.claude/hooks/notify.sh", 40, 0, false),
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill","input":{"skill":"caveman"}}]}}`,
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill","input":{"skill":"caveman"}}]}}`,
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill","input":{"skill":"ecc:plan"}}]}}`,
		`not json`,
	)
	hooks, skills := ScanTranscripts([]string{p}, 1<<20)
	if len(hooks) != 2 || hooks[0].Name != "post-edit-format.js" { // costliest first
		t.Fatalf("hooks = %+v", hooks)
	}
	h := hooks[0]
	if h.Runs != 3 || h.TotalMS != 15000 || h.MaxMS != 6000 || h.Failed != 1 || h.Timeouts != 1 || h.Event != "PostToolUse" {
		t.Fatalf("hook = %+v", h)
	}
	if len(skills) != 2 || skills[0].Name != "caveman" || skills[0].Uses != 2 {
		t.Fatalf("skills = %+v", skills)
	}
}

func TestScanReadsOnlyTheTailAndSkipsHugeLines(t *testing.T) {
	big := `{"attachment":{"type":"hook_success","command":"` + strings.Repeat("x", 2<<20) + `"}}`
	p := writeT(t, hookLine("Stop", "Stop", "old.sh", 1, 0, false), strings.Repeat(hookLine("Stop", "Stop", "pad.sh", 1, 0, false)+"\n", 5000), big, hookLine("Stop", "Stop", "new.sh", 2, 0, false))
	hooks, _ := ScanTranscripts([]string{p}, 200<<10)
	names := map[string]bool{}
	for _, h := range hooks {
		names[h.Name] = true
	}
	if names["old.sh"] || !names["new.sh"] {
		t.Fatalf("names = %v", names)
	}
}

func TestFlagsMarkSlowAndFailingHooks(t *testing.T) {
	hs := []Hook{{Name: "slow.js", Runs: 4, TotalMS: 20000, MaxMS: 9000}, {Name: "ok.sh", Runs: 100, TotalMS: 500, MaxMS: 20}, {Name: "bad.sh", Runs: 5, TotalMS: 50, MaxMS: 20, Failed: 3}}
	Flag(hs)
	if hs[0].Flag != "slow: 5.0 s per run" || hs[1].Flag != "" || hs[2].Flag != "fails 3 of 5 runs" {
		t.Fatalf("%+v", hs)
	}
}

func fakeProc(t *testing.T, root string, pid int, cmdline string, rssKB int) {
	d := filepath.Join(root, fmt.Sprint(pid))
	os.MkdirAll(d, 0o755)
	os.WriteFile(filepath.Join(d, "cmdline"), []byte(strings.ReplaceAll(cmdline, " ", "\x00")+"\x00"), 0o644)
	os.WriteFile(filepath.Join(d, "status"), []byte(fmt.Sprintf("Name:\tnode\nVmRSS:\t%d kB\n", rssKB)), 0o644)
}

func TestMCPServersFromUserProjectAndPluginConfigWithMemory(t *testing.T) {
	home := t.TempDir()
	plug := filepath.Join(home, "plug")
	os.MkdirAll(plug, 0o755)
	os.WriteFile(filepath.Join(plug, ".mcp.json"), []byte(`{"mcpServers":{"devtools":{"command":"npx","args":["-y","chrome-devtools-mcp@latest"]}}}`), 0o600)
	os.MkdirAll(filepath.Join(home, ".claude", "plugins"), 0o755)
	os.WriteFile(filepath.Join(home, ".claude", "plugins", "installed_plugins.json"),
		[]byte(fmt.Sprintf(`{"plugins":{"ecc@m":[{"installPath":%q}]}}`, plug)), 0o600)
	os.WriteFile(filepath.Join(home, ".claude.json"), []byte(`{"mcpServers":{
	  "tawn":{"type":"stdio","command":"/opt/tawn/bin/tawn","args":["serve","--token","SECRET-TOKEN"],"env":{"K":"SECRET-ENV"}},
	  "remote":{"type":"http","url":"https://x.example/mcp","headers":{"Authorization":"Bearer SECRET-HDR"}}},
	 "projects":{"/p":{"mcpServers":{"local":{"command":"python3","args":["/p/srv.py"]}}}}}`), 0o600)
	proc := t.TempDir()
	fakeProc(t, proc, 100, "/opt/tawn/bin/tawn serve --token SECRET-TOKEN", 150*1024)
	fakeProc(t, proc, 101, "node /x/chrome-devtools-mcp@latest", 80*1024)
	fakeProc(t, proc, 102, "node /x/chrome-devtools-mcp@latest --child", 20*1024)
	fakeProc(t, proc, 200, "bash", 5*1024)
	ms := MCPServers(home, []string{filepath.Join(home, ".claude")}, proc)
	by := map[string]MCP{}
	for _, m := range ms {
		by[m.Name] = m
	}
	if len(ms) != 4 {
		t.Fatalf("servers = %+v", ms)
	}
	if m := by["tawn"]; !m.Running || m.RSSMB != 150 || m.Kind != "stdio" || m.Source != "user" {
		t.Fatalf("tawn = %+v", m)
	}
	if m := by["devtools"]; !m.Running || m.RSSMB != 100 || m.Source != "plugin ecc" {
		t.Fatalf("devtools = %+v", m)
	}
	if m := by["remote"]; m.Kind != "http" || m.Running || m.RSSMB != 0 {
		t.Fatalf("remote = %+v", m)
	}
	if m := by["local"]; m.Running || m.Source != "project /p" {
		t.Fatalf("local = %+v", m)
	}
	for _, m := range ms { // secrets in args, env and headers must never be reported
		if b := fmt.Sprintf("%+v", m); strings.Contains(b, "SECRET") {
			t.Fatalf("leaked a secret: %s", b)
		}
	}
}

func TestGenericArgumentsDoNotMatchEveryMCPLookingProcess(t *testing.T) { // review 6
	home := t.TempDir()
	os.WriteFile(filepath.Join(home, ".claude.json"), []byte(`{"mcpServers":{
	  "tawn":{"command":"/opt/tawn/bin/tawn","args":["mcp"]},
	  "xerm":{"command":"xerm","args":["mcp"]},
	  "devtools":{"command":"npx","args":["-y","chrome-devtools-mcp@latest"]}},
	 "projects":{"/p":{"mcpServers":{"tawn":{"command":"/opt/tawn/bin/tawn","args":["mcp"]}}}}}`), 0o600)
	proc := t.TempDir()
	fakeProc(t, proc, 1, "/opt/tawn/bin/tawn mcp", 100*1024)
	fakeProc(t, proc, 2, "/home/u/.local/bin/xerm mcp --root /p", 20*1024)
	fakeProc(t, proc, 3, "node /x/node_modules/chrome-devtools-mcp/build/index.js", 60*1024)
	fakeProc(t, proc, 4, "node /home/u/mcp-health-check.js", 40*1024)
	ms := MCPServers(home, nil, proc)
	by := map[string]MCP{}
	n := 0
	for _, m := range ms {
		by[m.Name+"/"+m.Source] = m
		if m.Name == "tawn" {
			n++
		}
	}
	if n != 1 {
		t.Fatalf("the same server defined at two scopes is listed %d times: %+v", n, ms)
	}
	if by["tawn/user"].RSSMB != 100 || by["xerm/user"].RSSMB != 20 {
		t.Fatalf("tawn=%+v xerm=%+v", by["tawn/user"], by["xerm/user"])
	}
	if by["devtools/user"].RSSMB != 0 && by["devtools/user"].RSSMB != 60 {
		t.Fatalf("devtools = %+v", by["devtools/user"])
	}
	total := 0
	for _, m := range ms {
		total += m.RSSMB
	}
	if total > 180 { // 100 + 20 + 60 at most, never counted twice
		t.Fatalf("memory counted more than once: %d MB in %+v", total, ms)
	}
}

func TestHookNamesNeverCarryArguments(t *testing.T) { // review minor
	p := writeT(t, hookLine("Stop", "Stop", `curl -H 'Authorization: Bearer SECRETTOKEN' https://hooks.example/x`, 10, 0, false))
	hooks, _ := ScanTranscripts([]string{p}, 1<<20)
	if len(hooks) != 1 || strings.Contains(hooks[0].Name, "SECRET") || hooks[0].Name != "curl" {
		t.Fatalf("hooks = %+v", hooks)
	}
}

func TestEachAccountsOwnMCPConfigIsRead(t *testing.T) { // review minor
	home := t.TempDir()
	work := filepath.Join(home, ".claude-work")
	os.MkdirAll(work, 0o755)
	os.WriteFile(filepath.Join(work, ".claude.json"), []byte(`{"mcpServers":{"only-work":{"command":"x","args":["y"]}}}`), 0o600)
	ms := MCPServers(home, []string{work}, t.TempDir())
	if len(ms) != 1 || ms[0].Name != "only-work" || ms[0].Source != "user (.claude-work)" {
		t.Fatalf("ms = %+v", ms)
	}
}
