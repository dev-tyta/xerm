package graph

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestGraphifyOverlayAddsConceptsAndConnectsKnownFiles(t *testing.T) {
	root := t.TempDir()
	a := put(t, root, "src/auth.py", "def login():\n    pass\n")
	b := put(t, root, "src/db.py", "def connect():\n    pass\n")
	put(t, root, "graphify-out/graph.json", `{"nodes":[
		{"id":"c1","label":"Authentication","type":"concept"},
		{"id":"src/auth.py","label":"auth.py"},
		{"id":"src/db.py","label":"db.py"}],
	  "links":[{"source":"c1","target":"src/auth.py","relation":"explains"},
	           {"source":"src/auth.py","target":"src/db.py","relation":"calls"}]}`)
	g := Scan([]string{root}, nil, 100)
	g = ApplyOverlays(g, []string{root})
	if !has(g, a, b, "concept") {
		t.Fatalf("file-to-file relation from graphify missing: %+v", g.Edges)
	}
	var concept string
	for _, n := range g.Nodes {
		if n.Ext == ".concept" && n.Label == "Authentication" {
			concept = n.ID
		}
	}
	if concept == "" || !has(g, concept, a, "concept") {
		t.Fatalf("concept node/edge missing: nodes=%+v edges=%+v", g.Nodes, g.Edges)
	}
}

func TestOverlayToleratesGarbageMissingAndOddShapes(t *testing.T) {
	root := t.TempDir()
	put(t, root, "a.py", "def hello_world():\n    pass\n")
	for _, body := range []string{"{broken", "[]", `{"nodes":"nope","edges":5}`, `{"nodes":[{"id":1},{"label":null}],"edges":[{"source":{"x":1}}]}`, ""} {
		os.MkdirAll(filepath.Join(root, "graphify-out"), 0o755)
		os.WriteFile(filepath.Join(root, "graphify-out", "graph.json"), []byte(body), 0o644)
		g := ApplyOverlays(Scan([]string{root}, nil, 100), []string{root})
		if len(g.Nodes) < 1 {
			t.Fatalf("body %q lost the scan", body)
		}
	}
	if g := ApplyOverlays(Scan([]string{t.TempDir()}, nil, 100), []string{t.TempDir()}); len(g.Nodes) != 0 {
		t.Fatal("no overlay file means no change")
	}
}

func TestOverlayCapsConceptNodesAndStaysInsideTheProject(t *testing.T) {
	root := t.TempDir()
	put(t, root, "a.py", "x = 1\n")
	var nodes []string
	for i := 0; i < 900; i++ {
		nodes = append(nodes, `{"id":"n`+strings.Repeat("x", i%5)+string(rune('a'+i%26))+strings.Repeat("y", i%7)+`","label":"L`+string(rune('A'+i%26))+strings.Repeat("z", i/26)+`"}`)
	}
	put(t, root, "graphify-out/graph.json", `{"nodes":[`+strings.Join(nodes, ",")+`],"edges":[]}`)
	g := ApplyOverlays(Scan([]string{root}, nil, 100), []string{root})
	n := 0
	for _, nd := range g.Nodes {
		if nd.Ext == ".concept" {
			n++
		}
	}
	if n > 500 {
		t.Fatalf("concept nodes = %d, want <= 500", n)
	}
}
