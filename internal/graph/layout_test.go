package graph

import (
	"fmt"
	"math"
	"testing"
	"time"
)

func chain(n int) Graph {
	var g Graph
	for i := 0; i < n; i++ {
		g.Nodes = append(g.Nodes, Node{ID: fmt.Sprintf("/p/f%04d.py", i), Label: fmt.Sprintf("f%04d.py", i), Project: "p", Community: i % 7})
		if i > 0 {
			g.Edges = append(g.Edges, Edge{g.Nodes[i-1].ID, g.Nodes[i].ID, "import"})
		}
		if i > 5 && i%3 == 0 {
			g.Edges = append(g.Edges, Edge{g.Nodes[i-5].ID, g.Nodes[i].ID, "uses"})
		}
	}
	return g
}

func TestLayoutDeterministic(t *testing.T) {
	g := chain(80)
	a, b := Layout(g), Layout(g)
	if len(a) != 80 {
		t.Fatalf("positions = %d", len(a))
	}
	for id, p := range a {
		if q := b[id]; p != q {
			t.Fatalf("%s: %v != %v", id, p, q)
		}
	}
}

func TestLayoutKeepsNodesApartAndWithinBounds(t *testing.T) {
	pos := Layout(chain(60))
	min := math.MaxFloat64
	ids := make([]string, 0, len(pos))
	for id, p := range pos {
		ids = append(ids, id)
		if p.X < 0 || p.X > 1 || p.Y < 0 || p.Y > 1 || math.IsNaN(p.X) || math.IsNaN(p.Y) {
			t.Fatalf("%s out of the unit square: %v", id, p)
		}
	}
	for i := range ids {
		for j := i + 1; j < len(ids); j++ {
			d := math.Hypot(pos[ids[i]].X-pos[ids[j]].X, pos[ids[i]].Y-pos[ids[j]].Y)
			if d < min {
				min = d
			}
		}
	}
	if min < 0.002 {
		t.Fatalf("two nodes nearly on top of each other: %.5f", min)
	}
}

func TestConnectedNodesEndUpCloserThanRandomPairs(t *testing.T) {
	g := chain(60)
	pos := Layout(g)
	var edgeSum, n float64
	for _, e := range g.Edges {
		edgeSum += math.Hypot(pos[e.From].X-pos[e.To].X, pos[e.From].Y-pos[e.To].Y)
		n++
	}
	var all, m float64
	for i := 0; i < len(g.Nodes); i += 4 {
		for j := i + 7; j < len(g.Nodes); j += 11 {
			all += math.Hypot(pos[g.Nodes[i].ID].X-pos[g.Nodes[j].ID].X, pos[g.Nodes[i].ID].Y-pos[g.Nodes[j].ID].Y)
			m++
		}
	}
	if edgeSum/n >= all/m {
		t.Fatalf("edges avg %.3f not shorter than random pairs %.3f", edgeSum/n, all/m)
	}
}

func TestLayout2000NodesUnder2s(t *testing.T) {
	g := chain(2000)
	start := time.Now()
	pos := Layout(g)
	budget := 2 * time.Second
	if raceOn {
		budget = 20 * time.Second // the race detector slows this 5-10x; the real budget is checked without it
	}
	if d := time.Since(start); d > budget || len(pos) != 2000 {
		t.Fatalf("took %v for %d nodes", d, len(pos))
	}
}

func TestEmptyAndSingleNodeGraphs(t *testing.T) {
	if len(Layout(Graph{})) != 0 {
		t.Fatal("empty graph")
	}
	if p := Layout(Graph{Nodes: []Node{{ID: "a"}}}); len(p) != 1 || p["a"].X != 0.5 || p["a"].Y != 0.5 {
		t.Fatalf("single node = %v", p)
	}
}

func TestIsolatedFilesGoOnTheRingAndDoNotDistortTheCluster(t *testing.T) {
	g := chain(30)
	for i := 0; i < 40; i++ {
		g.Nodes = append(g.Nodes, Node{ID: fmt.Sprintf("/p/lonely%02d.md", i), Label: "x", Project: "p"})
	}
	pos := Layout(g)
	var minX, maxX = 1.0, 0.0
	for i := 0; i < 30; i++ {
		p := pos[g.Nodes[i].ID]
		minX, maxX = math.Min(minX, p.X), math.Max(maxX, p.X)
	}
	if maxX-minX < 0.4 {
		t.Fatalf("the connected cluster is squeezed into %.2f of the canvas", maxX-minX)
	}
	for i := 30; i < 70; i++ {
		p := pos[g.Nodes[i].ID]
		if d := math.Hypot(p.X-0.5, p.Y-0.5); math.Abs(d-0.47) > 0.001 {
			t.Fatalf("isolated node %d off the ring: %.3f", i, d)
		}
	}
}
