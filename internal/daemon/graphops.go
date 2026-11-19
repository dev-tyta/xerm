package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"runtime/debug"
	"sort"
	"strings"
	"sync"
	"time"

	"xerm/internal/graph"
	"xerm/internal/store"
)

type graphState struct {
	mu       sync.Mutex
	building bool
	at       time.Time
	sig      string
	g        graph.Graph
	pos      map[string]graph.Pos
	q        *graph.Query
	roots    []string
}

func newStore(t interface{ Helper() }, drop string) *store.Store { return store.New("", drop) }

var projectMarkers = []string{".git", "go.mod", "package.json", "pyproject.toml", "Cargo.toml", "requirements.txt", "setup.py"}

func hasMarker(dir string) bool {
	for _, m := range projectMarkers {
		if _, err := os.Stat(filepath.Join(dir, m)); err == nil {
			return true
		}
	}
	return false
}

// safeRoots keeps only real project folders: inside the home folder, not the home folder itself, carrying
// a project marker (.git, go.mod, package.json, ...). A folder that merely contains projects (~/Documents,
// ~/Documents/GitHub) is dropped, because mapping it would swallow everything under it.
func safeRoots(in []string, home string) []string {
	home = filepath.Clean(home)
	var cand []string
	seen := map[string]bool{}
	for _, r := range in {
		r = filepath.Clean(r)
		if r == "/" || r == home || seen[r] || !strings.HasPrefix(r, home+string(filepath.Separator)) {
			continue
		}
		if fi, err := os.Stat(r); err != nil || !fi.IsDir() || !hasMarker(r) {
			continue
		}
		seen[r] = true
		cand = append(cand, r)
	}
	sort.Strings(cand)
	var out []string
	for _, r := range cand {
		parent := false
		for _, o := range cand {
			if o != r && strings.HasPrefix(o, r+string(filepath.Separator)) {
				parent = true // contains another project: too broad
			}
		}
		if !parent {
			out = append(out, r)
		}
	}
	return out
}

func (d *Daemon) graphRoots() []string {
	home, _ := os.UserHomeDir()
	if d.GraphRoots != nil {
		return safeRoots(d.GraphRoots(), home)
	}
	var cwds []string
	for _, v := range d.views() {
		cwds = append(cwds, v.CWD)
	}
	roots := safeRoots(cwds, home)
	if len(roots) > 8 {
		roots = roots[:8]
	}
	return roots
}

// ensureGraph starts a background build when the cached graph is older than a minute or the roots changed.
func (d *Daemon) ensureGraph() {
	gs := &d.gstate
	gs.mu.Lock()
	defer gs.mu.Unlock()
	roots := d.graphRoots()
	sig := strings.Join(roots, "\x00")
	if gs.building || (gs.sig == sig && time.Since(gs.at) < time.Minute && gs.q != nil) {
		return
	}
	gs.building = true
	var edits [][]string
	for _, v := range d.views() {
		if len(v.Files) > 1 {
			edits = append(edits, v.Files)
		}
	}
	go func() {
		defer debug.FreeOSMemory()
		g := graph.ApplyOverlays(graph.Scan(roots, edits, 2000), roots)
		pos := graph.Layout(g)
		gs.mu.Lock()
		gs.g, gs.pos, gs.q, gs.roots, gs.sig, gs.at, gs.building = g, pos, graph.NewQuery(g), roots, sig, time.Now(), false
		gs.mu.Unlock()
	}()
}

type listNode struct {
	ID        string  `json:"id"`
	Label     string  `json:"label"`
	Project   string  `json:"project"`
	Ext       string  `json:"ext"`
	Degree    int     `json:"degree"`
	Community int     `json:"community"`
	X         float64 `json:"x"`
	Y         float64 `json:"y"`
}

func (d *Daemon) graphOp(op string, raw json.RawMessage) (any, error) {
	d.ensureGraph()
	gs := &d.gstate
	gs.mu.Lock()
	defer gs.mu.Unlock()
	if gs.q == nil {
		return map[string]any{"building": true}, nil
	}
	switch op {
	case "graph.get":
		nodes := make([]listNode, 0, len(gs.g.Nodes))
		for _, n := range gs.g.Nodes {
			p := gs.pos[n.ID]
			nodes = append(nodes, listNode{n.ID, n.Label, n.Project, n.Ext, n.Degree, n.Community, p.X, p.Y})
		}
		return map[string]any{"building": false, "nodes": nodes, "edges": gs.g.Edges, "communities": gs.g.Communities,
			"truncated": gs.g.Truncated, "roots": gs.roots}, nil
	case "graph.node":
		var a struct {
			ID string `json:"id"`
		}
		if json.Unmarshal(raw, &a) != nil || a.ID == "" {
			return nil, errors.New("id is required")
		}
		var node *graph.Node
		for i := range gs.g.Nodes {
			if gs.g.Nodes[i].ID == a.ID {
				node = &gs.g.Nodes[i]
			}
		}
		if node == nil {
			return nil, errors.New("not a file in the scanned projects")
		}
		in, out := gs.q.Neighbors(a.ID)
		return map[string]any{"node": node, "in": in, "out": out, "impact": gs.q.Impact(a.ID, 3)}, nil
	}
	return nil, errors.New("unknown op")
}
