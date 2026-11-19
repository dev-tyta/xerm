package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"time"

	"xerm/internal/hours"
	"xerm/internal/toolbox"
)

func graphDaemon(t *testing.T) (*Daemon, string) {
	t.Helper()
	d, _, home := accountDaemon(t)
	t.Setenv("HOME", home) // project roots must live inside the (test) home folder
	proj := filepath.Join(home, "work", "demo")
	os.MkdirAll(filepath.Join(proj, "app"), 0o755)
	os.MkdirAll(filepath.Join(proj, ".git"), 0o755)
	os.WriteFile(filepath.Join(proj, "app", "models.py"), []byte("class Customer:\n    pass\n\ndef make_customer():\n    pass\n"), 0o644)
	os.WriteFile(filepath.Join(proj, "app", "views.py"), []byte("from app import models\n\ndef show():\n    return models.make_customer()\n"), 0o644)
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"claude","id":"s1","cwd":"`+proj+`","status":"done","updated":`+jsonNow()+`}`), 0o644)
	d.Store = newStore(t, drop)
	d.GraphRoots = func() []string { return []string{proj} }
	d.Tick(time.Now(), false)
	return d, proj
}

func jsonNow() string { b, _ := json.Marshal(time.Now().Unix()); return string(b) }

func waitGraph(t *testing.T, d *Daemon) map[string]any {
	t.Helper()
	for i := 0; i < 100; i++ {
		res, err := d.Handle("graph.get", nil)
		if err != nil {
			t.Fatal(err)
		}
		b, _ := json.Marshal(res)
		var m map[string]any
		json.Unmarshal(b, &m)
		if m["building"] != true {
			return m
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("graph never finished building")
	return nil
}

func TestGraphGetReturnsPositionedNodesAndEdges(t *testing.T) {
	d, proj := graphDaemon(t)
	m := waitGraph(t, d)
	nodes, _ := m["nodes"].([]any)
	edges, _ := m["edges"].([]any)
	if len(nodes) != 2 || len(edges) == 0 {
		t.Fatalf("graph = %v", m)
	}
	first := nodes[0].(map[string]any)
	if _, ok := first["x"]; !ok || !strings.HasPrefix(first["id"].(string), proj) {
		t.Fatalf("node = %v", first)
	}
	if _, has := first["symbols"]; has {
		t.Fatal("the list reply must stay small: symbols come from graph.node")
	}
}

func TestGraphNodeHasSymbolsNeighborsAndImpact(t *testing.T) {
	d, proj := graphDaemon(t)
	waitGraph(t, d)
	id := filepath.Join(proj, "app", "models.py")
	res, err := d.Handle("graph.node", json.RawMessage(`{"id":"`+id+`"}`))
	if err != nil {
		t.Fatal(err)
	}
	b, _ := json.Marshal(res)
	s := string(b)
	for _, want := range []string{`"Customer"`, `"make_customer"`, "views.py", `"impact"`} {
		if !strings.Contains(s, want) {
			t.Fatalf("missing %s in %s", want, s)
		}
	}
	if _, err := d.Handle("graph.node", json.RawMessage(`{"id":"/etc/passwd"}`)); err == nil {
		t.Fatal("a file outside the scanned projects must not be served")
	}
}

func TestGraphRootsNeverIncludeHomeOrRoot(t *testing.T) {
	home, _ := os.UserHomeDir()
	if got := safeRoots([]string{home, "/", filepath.Join(home, "x-does-not-exist")}, home); len(got) != 0 {
		t.Fatalf("roots = %v", got)
	}
}

func TestSafeRootsRejectBroadFoldersAndParentsOfProjects(t *testing.T) { // review C2
	home := t.TempDir()
	mk := func(rel string, marker bool) string {
		p := filepath.Join(home, rel)
		os.MkdirAll(p, 0o755)
		if marker {
			os.MkdirAll(filepath.Join(p, ".git"), 0o755)
		}
		return p
	}
	proj := mk("Documents/GitHub/app", true)
	parent := mk("Documents/GitHub", false)
	docs := mk("Documents", false)
	loose := mk("scratch", false)
	outside := t.TempDir()
	got := safeRoots([]string{home, docs, parent, proj, loose, outside, "/"}, home)
	if len(got) != 1 || got[0] != proj {
		t.Fatalf("roots = %v, want only %s", got, proj)
	}
}

func TestToolboxOpReturnsHooksSkillsAndMCPFromRecentSessions(t *testing.T) {
	d, _, home := accountDaemon(t)
	t.Setenv("HOME", home)
	sid := "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
	p := seedSession(t, filepath.Join(home, ".claude", "projects"), "Default", sid)
	f, _ := os.OpenFile(p, os.O_APPEND|os.O_WRONLY, 0o600)
	f.WriteString(`{"attachment":{"type":"hook_success","hookEvent":"Stop","command":"bash x/notify.sh","durationMs":3000,"exitCode":0}}` + "\n")
	f.Close()
	d.Tick(time.Now(), false)
	d.toolboxOp()
	deadline := time.Now().Add(5 * time.Second)
	var res map[string]any
	for time.Now().Before(deadline) {
		r, _ := d.toolboxOp()
		res = r.(map[string]any)
		if res["building"] == false && res["hooks"] != nil {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	hooks, _ := res["hooks"].([]toolbox.Hook)
	if len(hooks) != 1 || hooks[0].Name != "notify.sh" || hooks[0].Flag == "" {
		t.Fatalf("res = %+v", res)
	}
	if _, ok := res["mcp"]; !ok {
		t.Fatal("no mcp list")
	}
}

func TestReportOpGivesMarkdownAndRejectsBadInput(t *testing.T) {
	d, _, _ := accountDaemon(t)
	d.HoursStore = &hours.Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	raw, err := call(t, d, "report.get", map[string]string{"period": "week"})
	if err != nil || !strings.Contains(string(raw), "Weekly report") {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
	if _, err := call(t, d, "report.get", map[string]string{"date": "yesterday"}); err == nil {
		t.Fatal("bad date accepted")
	}
	if _, err := call(t, d, "report.get", map[string]string{"period": "year"}); err == nil {
		t.Fatal("bad period accepted")
	}
}

func TestReportForADayInAnotherWeekUsesThatWeeksHours(t *testing.T) {
	d, _, _ := accountDaemon(t)
	st := &hours.Store{Path: filepath.Join(t.TempDir(), "h.jsonl")}
	d.HoursStore = st
	old := time.Date(2026, 11, 3, 10, 0, 0, 0, time.Local) // two weeks before the daemon's "now"
	st.Merge(map[string]map[int64]int{"oldproj": {old.Unix() / 600: 1}})
	raw, err := call(t, d, "report.get", map[string]string{"date": "2026-11-03"})
	if err != nil || !strings.Contains(string(raw), "oldproj") {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
}

func TestToolboxListsInstalledPluginsSkillsAndConfiguredHooksNotJustUsedOnes(t *testing.T) {
	d, _, home := accountDaemon(t)
	t.Setenv("HOME", home)
	plug := filepath.Join(home, "cache", "caveman")
	os.MkdirAll(filepath.Join(plug, "skills", "caveman"), 0o755)
	os.WriteFile(filepath.Join(plug, "skills", "caveman", "SKILL.md"), []byte("x"), 0o644)
	os.MkdirAll(filepath.Join(home, ".claude", "plugins"), 0o755)
	os.WriteFile(filepath.Join(home, ".claude", "plugins", "installed_plugins.json"), []byte(`{"plugins":{"caveman@caveman":[{"installPath":"`+plug+`"}]}}`), 0o644)
	os.WriteFile(filepath.Join(home, ".claude", "settings.json"), []byte(`{"enabledPlugins":{"caveman@caveman":true},"hooks":{"Stop":[{"hooks":[{"command":"bash ~/x/notify.sh"}]}]}}`), 0o644)
	d.buildToolbox()
	r, _ := d.toolboxOp()
	res := r.(map[string]any)
	if pl, _ := res["plugins"].([]toolbox.Plugin); len(pl) != 1 || pl[0].Name != "caveman" || !pl[0].Enabled {
		t.Fatalf("plugins = %+v", res["plugins"])
	}
	found := false
	for _, s := range res["skills"].([]toolbox.Skill) {
		if s.Name == "caveman:caveman" && s.Installed && s.Uses == 0 {
			found = true
		}
	}
	if !found {
		t.Fatalf("installed but unused skill missing: %+v", res["skills"])
	}
	hf := false
	for _, h := range res["hooks"].([]toolbox.Hook) {
		if h.Name == "notify.sh" && h.Runs == 0 {
			hf = true
		}
	}
	if !hf {
		t.Fatalf("configured hook missing: %+v", res["hooks"])
	}
}
