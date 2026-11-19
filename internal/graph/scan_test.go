package graph

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"testing"
	"time"
)

func put(t *testing.T, root, rel, body string) string {
	t.Helper()
	p := filepath.Join(root, rel)
	os.MkdirAll(filepath.Dir(p), 0o755)
	os.WriteFile(p, []byte(body), 0o644)
	return p
}

func has(g Graph, from, to, kind string) bool {
	for _, e := range g.Edges {
		if e.From == from && e.To == to && e.Kind == kind {
			return true
		}
	}
	return false
}

func TestMarkdownAndWikilinks(t *testing.T) {
	root := t.TempDir()
	idx := put(t, root, "index.md", "See [guide](docs/guide.md#intro), [[Notes]] and [web](https://x.com).\n")
	guide := put(t, root, "docs/guide.md", "Back to [home](../index.md).\n")
	notes := put(t, root, "Notes.md", "# notes\n")
	g := Scan([]string{root}, nil, 100)
	if !has(g, idx, guide, "link") || !has(g, guide, idx, "link") || !has(g, idx, notes, "link") {
		t.Fatalf("edges = %+v", g.Edges)
	}
	for _, e := range g.Edges {
		if e.To == "https://x.com" {
			t.Fatal("web link became an edge")
		}
	}
}

func TestImportsPerLanguage(t *testing.T) {
	root := t.TempDir()
	put(t, root, "go.mod", "module example.com/app\n\ngo 1.22\n")
	main := put(t, root, "cmd/main.go", "package main\nimport (\n\t\"fmt\"\n\t\"example.com/app/internal/util\"\n)\n")
	util := put(t, root, "internal/util/util.go", "package util\n")
	py := put(t, root, "app/main.py", "from app import helpers\nimport app.models, os\nfrom .sibling import x\n")
	helpers := put(t, root, "app/helpers.py", "")
	models := put(t, root, "app/models.py", "")
	sib := put(t, root, "app/sibling.py", "")
	ts := put(t, root, "web/app.ts", "import { a } from './lib/a';\nconst b = require('../shared/b.js');\nimport('./c');\n")
	a := put(t, root, "web/lib/a.ts", "")
	b := put(t, root, "shared/b.js", "")
	c := put(t, root, "web/c.tsx", "")
	g := Scan([]string{root}, nil, 100)
	for _, want := range [][2]string{{main, util}, {py, helpers}, {py, models}, {py, sib}, {ts, a}, {ts, b}, {ts, c}} {
		if !has(g, want[0], want[1], "import") {
			t.Errorf("missing import edge %s -> %s\nedges=%+v", want[0], want[1], g.Edges)
		}
	}
}

func TestEditedTogetherEdges(t *testing.T) {
	root := t.TempDir()
	a, b, c := put(t, root, "a.py", ""), put(t, root, "b.py", ""), put(t, root, "c.py", "")
	g := Scan([]string{root}, [][]string{{a, b}, {a, b, "/elsewhere/not-a-node.py"}, {c}}, 100)
	if !has(g, a, b, "edited") && !has(g, b, a, "edited") {
		t.Fatalf("edges = %+v", g.Edges)
	}
	n := 0
	for _, e := range g.Edges {
		if e.Kind == "edited" {
			n++
		}
		if e.From == c || e.To == c {
			t.Fatal("a file edited alone must not get an edge")
		}
	}
	if n != 1 {
		t.Fatalf("edited edges = %d, want 1 (deduplicated across sessions)", n)
	}
}

func TestIgnoresNodeModulesGitAndGitignore(t *testing.T) {
	root := t.TempDir()
	keep := put(t, root, "src/keep.js", "")
	put(t, root, "node_modules/pkg/index.js", "")
	put(t, root, ".git/config", "")
	put(t, root, "build/out.js", "")
	put(t, root, "secret.log", "")
	put(t, root, ".gitignore", "build/\n*.log\n")
	g := Scan([]string{root}, nil, 100)
	got := map[string]bool{}
	for _, n := range g.Nodes {
		got[n.ID] = true
	}
	if !got[keep] || len(g.Nodes) != 1 {
		t.Fatalf("nodes = %+v", g.Nodes)
	}
}

func TestCapsNodeCount(t *testing.T) {
	root := t.TempDir()
	for i := 0; i < 60; i++ {
		put(t, root, fmt.Sprintf("f%02d.py", i), "")
	}
	g := Scan([]string{root}, nil, 25)
	if len(g.Nodes) != 25 || !g.Truncated {
		t.Fatalf("nodes=%d truncated=%v", len(g.Nodes), g.Truncated)
	}
}

func TestNodesCarryProjectAndLabel(t *testing.T) {
	root := filepath.Join(t.TempDir(), "myproj")
	p := put(t, root, "src/a.py", "")
	g := Scan([]string{root}, nil, 10)
	if len(g.Nodes) != 1 || g.Nodes[0].ID != p || g.Nodes[0].Project != "myproj" || g.Nodes[0].Label != "src/a.py" {
		t.Fatalf("nodes = %+v", g.Nodes)
	}
}

func TestFifoInsideARepoDoesNotHangTheScan(t *testing.T) { // review I2
	root := t.TempDir()
	put(t, root, "ok.md", "# fine\n")
	if err := syscall.Mkfifo(filepath.Join(root, "pipe.md"), 0o644); err != nil {
		t.Skip("mkfifo unavailable")
	}
	done := make(chan Graph, 1)
	go func() { done <- Scan([]string{root}, nil, 100) }()
	select {
	case g := <-done:
		if len(g.Nodes) != 1 {
			t.Fatalf("nodes = %+v", g.Nodes)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("Scan hung on a FIFO")
	}
}

func TestSymlinksAreNeverFollowed(t *testing.T) { // review I2
	outside := t.TempDir()
	put(t, outside, "secret.md", "# SECRET HEADING\n")
	root := t.TempDir()
	put(t, root, "real.md", "# real\n")
	os.Symlink(filepath.Join(outside, "secret.md"), filepath.Join(root, "notes.md"))
	os.Symlink(outside, filepath.Join(root, "linkdir"))
	g := Scan([]string{root}, nil, 100)
	for _, n := range g.Nodes {
		if n.Label != "real.md" {
			t.Fatalf("a symlink became a node: %+v", n)
		}
		for _, s := range n.Symbols {
			if strings.Contains(s.Name, "SECRET") {
				t.Fatal("content from outside the project leaked")
			}
		}
	}
}

func TestWalkStopsOnceThereAreEnoughFiles(t *testing.T) { // review C2
	root := t.TempDir()
	for i := 0; i < 400; i++ {
		put(t, root, fmt.Sprintf("d%02d/f%03d.py", i%20, i), "x = 1\\n")
	}
	g := Scan([]string{root}, nil, 50)
	if len(g.Nodes) != 50 || !g.Truncated {
		t.Fatalf("nodes=%d truncated=%v", len(g.Nodes), g.Truncated)
	}
}

func TestBigDataFilesAreNodesButNeverRead(t *testing.T) { // review C2
	root := t.TempDir()
	big := strings.Repeat(`{"k":"v"},`, 200_000)
	put(t, root, "data.json", "["+big+"{}]")
	put(t, root, "a.py", "import data\\n")
	var before, after runtime.MemStats
	runtime.GC()
	runtime.ReadMemStats(&before)
	g := Scan([]string{root}, nil, 100)
	runtime.ReadMemStats(&after)
	if len(g.Nodes) != 2 {
		t.Fatalf("nodes = %d", len(g.Nodes))
	}
	if grown := after.TotalAlloc - before.TotalAlloc; grown > 8<<20 {
		t.Fatalf("scanning allocated %d MB for a 2 MB json file: data files must not be read", grown>>20)
	}
}
