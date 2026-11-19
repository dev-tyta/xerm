package graph

import (
	"fmt"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// Community is a group of closely connected files.
type Community struct {
	ID      int      `json:"id"`
	Name    string   `json:"name"`
	Size    int      `json:"size"`
	Central []string `json:"central"` // labels of the best-connected files
}

var wordRe = regexp.MustCompile(`[A-Za-z_][A-Za-z0-9_]{3,}`)

// addUses links a code file to the files that define the (unique, reasonably long) names it really
// mentions in code, but only when it depends on that file: it imports it (or something in the same folder,
// which is how Go packages work) or lives in the same folder. Comments, strings and prose never count.
func addUses(files []fileInfo, nodes map[string]Node, srcs map[string]string, imports map[string]map[string]bool, add func(a, b, k string)) {
	type key struct{ root, name string }
	defs := map[key][]string{}
	for _, f := range files {
		for _, s := range nodes[f.path].Symbols {
			if len(s.Name) >= 4 && (s.Kind == "func" || s.Kind == "type" || s.Kind == "class") {
				k := key{f.root, s.Name}
				if l := defs[k]; len(l) == 0 || l[len(l)-1] != f.path {
					defs[k] = append(defs[k], f.path)
				}
			}
		}
	}
	for _, f := range files {
		ext := nodes[f.path].Ext
		if ext == ".md" || ext == ".json" || ext == ".yml" || ext == ".yaml" || ext == ".toml" || ext == ".html" || ext == ".css" {
			continue
		}
		reach := map[string]bool{filepath.Dir(f.path): true} // folders this file depends on
		for target := range imports[f.path] {
			reach[filepath.Dir(target)] = true
		}
		seen := map[string]bool{}
		for _, w := range wordRe.FindAllString(stripNoise(ext, srcs[f.path]), 6000) {
			if seen[w] {
				continue
			}
			seen[w] = true
			if d := defs[key{f.root, w}]; len(d) == 1 && d[0] != f.path && reach[filepath.Dir(d[0])] {
				add(f.path, d[0], "uses")
			}
		}
	}
}

var weight = map[string]int{"import": 3, "uses": 2, "link": 2, "concept": 2, "edited": 1}

// finalize computes degree, communities (label propagation) and their names.
func (g *Graph) finalize() {
	idx := map[string]int{}
	for i, n := range g.Nodes {
		idx[n.ID] = i
	}
	type nb struct{ to, w int }
	adj := make([][]nb, len(g.Nodes))
	deg := make([]map[int]bool, len(g.Nodes))
	for i := range deg {
		deg[i] = map[int]bool{}
	}
	for _, e := range g.Edges {
		a, ok1 := idx[e.From]
		b, ok2 := idx[e.To]
		if !ok1 || !ok2 || a == b {
			continue
		}
		w := weight[e.Kind]
		adj[a] = append(adj[a], nb{b, w})
		adj[b] = append(adj[b], nb{a, w})
		deg[a][b], deg[b][a] = true, true
	}
	// Seed each file with the label of its folder (modules usually follow folders), then let strongly
	// connected files move to a neighbouring group, but only when that beats staying put.
	label := make([]int, len(g.Nodes))
	firstInDir := map[string]int{}
	for i, n := range g.Nodes {
		d := n.Project + "|" + parentDir(n.Label)
		if f, ok := firstInDir[d]; ok {
			label[i] = f
		} else {
			firstInDir[d] = i
			label[i] = i
		}
	}
	for it := 0; it < 8; it++ {
		changed := false
		for i := range g.Nodes {
			if len(adj[i]) == 0 {
				continue
			}
			score := map[int]int{}
			for _, n := range adj[i] {
				score[label[n.to]] += n.w
			}
			best, bw := label[i], score[label[i]] // staying is the baseline
			for l, w := range score {
				if w > bw || (w == bw && l < best && l != label[i] && w > score[label[i]]) {
					best, bw = l, w
				}
			}
			if best != label[i] {
				label[i], changed = best, true
			}
		}
		if !changed {
			break
		}
	}
	groups := map[int][]int{}
	for i, l := range label {
		groups[l] = append(groups[l], i)
	}
	var keys []int
	for k := range groups {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(a, b int) bool {
		if len(groups[keys[a]]) != len(groups[keys[b]]) {
			return len(groups[keys[a]]) > len(groups[keys[b]])
		}
		return keys[a] < keys[b]
	})
	g.Communities = nil
	for ci, k := range keys {
		members := groups[k]
		sort.Slice(members, func(a, b int) bool {
			if len(deg[members[a]]) != len(deg[members[b]]) {
				return len(deg[members[a]]) > len(deg[members[b]])
			}
			return members[a] < members[b]
		})
		dirs := map[string]int{}
		for _, m := range members {
			dirs[parentDir(g.Nodes[m].Label)]++
			g.Nodes[m].Community = ci
		}
		name, best := "", -1
		for d, c := range dirs {
			if c > best || (c == best && d < name) {
				name, best = d, c
			}
		}
		if name == "" || name == "." {
			name = strings.TrimSuffix(filepath.Base(g.Nodes[members[0]].Label), g.Nodes[members[0]].Ext)
		}
		c := Community{ID: ci, Name: g.Nodes[members[0]].Project + "/" + name, Size: len(members)}
		for _, m := range members {
			if len(c.Central) < 3 && len(deg[m]) > 0 {
				c.Central = append(c.Central, g.Nodes[m].Label)
			}
		}
		g.Communities = append(g.Communities, c)
	}
	for i := range g.Nodes {
		g.Nodes[i].Degree = len(deg[i])
	}
}

func firstSegment(label string) string {
	if i := strings.Index(label, "/"); i > 0 {
		return label[:i]
	}
	return "."
}

// ---- queries ----

// Nb is a neighbouring file and how it is connected.
type Nb struct {
	Other string `json:"other"`
	Kind  string `json:"kind"`
}

// Found is a symbol or file match.
type Found struct {
	File string `json:"file"`
	Name string `json:"name"`
	Kind string `json:"kind"`
	Line int    `json:"line"`
}

// Query answers questions about a graph.
type Query struct {
	g       Graph
	in, out map[string][]Nb
	und     map[string][]string
	byID    map[string]Node
}

// NewQuery indexes g for lookups.
func NewQuery(g Graph) *Query {
	q := &Query{g: g, in: map[string][]Nb{}, out: map[string][]Nb{}, und: map[string][]string{}, byID: map[string]Node{}}
	for _, n := range g.Nodes {
		q.byID[n.ID] = n
	}
	for _, e := range g.Edges {
		q.out[e.From] = append(q.out[e.From], Nb{e.To, e.Kind})
		q.in[e.To] = append(q.in[e.To], Nb{e.From, e.Kind})
		q.und[e.From] = append(q.und[e.From], e.To)
		q.und[e.To] = append(q.und[e.To], e.From)
	}
	return q
}

// Neighbors returns who depends on a file (in) and what it depends on (out).
func (q *Query) Neighbors(id string) (in, out []Nb) { return q.in[id], q.out[id] }

// Path is the shortest chain of connected files between two files, or nil.
func (q *Query) Path(from, to string) []string {
	if _, ok := q.byID[from]; !ok {
		return nil
	}
	prev := map[string]string{from: ""}
	queue := []string{from}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		if cur == to {
			var p []string
			for n := to; n != ""; n = prev[n] {
				p = append([]string{n}, p...)
			}
			return p
		}
		next := append([]string(nil), q.und[cur]...)
		sort.Strings(next)
		for _, n := range next {
			if _, seen := prev[n]; !seen {
				prev[n] = cur
				queue = append(queue, n)
			}
		}
	}
	return nil
}

// Impact lists files that (transitively, up to depth) import, use or link to id: what a change may affect.
func (q *Query) Impact(id string, depth int) []string {
	seen := map[string]bool{id: true}
	frontier := []string{id}
	var out []string
	for d := 0; d < depth && len(frontier) > 0; d++ {
		var next []string
		for _, f := range frontier {
			for _, nb := range q.in[f] {
				if nb.Kind == "edited" || seen[nb.Other] {
					continue
				}
				seen[nb.Other] = true
				out = append(out, nb.Other)
				next = append(next, nb.Other)
			}
		}
		frontier = next
	}
	sort.Strings(out)
	return out
}

// Find matches symbol names first (exact, then substring) and then file paths.
func (q *Query) Find(query string, limit int) []Found {
	needle := strings.ToLower(strings.TrimSpace(query))
	if needle == "" {
		return nil
	}
	var exact, part, files []Found
	for _, n := range q.g.Nodes {
		for _, s := range n.Symbols {
			l := strings.ToLower(s.Name)
			switch {
			case l == needle:
				exact = append(exact, Found{n.ID, s.Name, s.Kind, s.Line})
			case strings.Contains(l, needle):
				part = append(part, Found{n.ID, s.Name, s.Kind, s.Line})
			}
		}
		if strings.Contains(strings.ToLower(n.Label), needle) {
			files = append(files, Found{n.ID, n.Label, "file", 1})
		}
	}
	all := append(append(exact, part...), files...)
	if len(all) > limit {
		all = all[:limit]
	}
	return all
}

// Overview is a short text map of the project for an agent to orient itself.
func (q *Query) Overview(limit int) string {
	var b strings.Builder
	proj := map[string]int{}
	for _, n := range q.g.Nodes {
		proj[n.Project]++
	}
	var names []string
	for p := range proj {
		names = append(names, p)
	}
	sort.Strings(names)
	for _, p := range names {
		fmt.Fprintf(&b, "%s: %d files\n", p, proj[p])
	}
	if q.g.Truncated {
		b.WriteString("(scan was truncated at the node cap)\n")
	}
	shown, alone := 0, 0
	for _, c := range q.g.Communities {
		if c.Size < 2 {
			alone++
			continue
		}
		if shown < limit {
			fmt.Fprintf(&b, "- %s (%d files); central: %s\n", c.Name, c.Size, strings.Join(c.Central, ", "))
			shown++
		}
	}
	if alone > 0 {
		fmt.Fprintf(&b, "%d standalone file(s) with no connections\n", alone)
	}
	return b.String()
}

func parentDir(label string) string {
	if i := strings.LastIndex(label, "/"); i > 0 {
		return label[:i]
	}
	return "."
}
