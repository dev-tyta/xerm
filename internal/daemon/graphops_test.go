package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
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
