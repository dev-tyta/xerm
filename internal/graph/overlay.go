package graph

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
)

// maxConcepts bounds how many non-file concept nodes an overlay may add.
const maxConcepts = 500

var overlayFiles = []string{"graphify-out/graph.json", "graph.json", ".graphify/graph.json"}

// ApplyOverlays merges optional knowledge graphs found in the project roots (graphify's graph.json and
// similar) into g. The format is read tolerantly: anything unreadable or oddly shaped is skipped, so a
// bad file never breaks the map. Nodes that name a scanned file connect to it; the rest become concepts.
func ApplyOverlays(g Graph, roots []string) Graph {
	byRel := map[string]string{}
	for _, n := range g.Nodes {
		byRel[n.Label] = n.ID
	}
	seen := map[[2]string]bool{}
	for _, e := range g.Edges {
		seen[[2]string{e.From + "\x00" + e.To, e.Kind}] = true
	}
	concepts := 0
	for _, root := range roots {
		for _, rel := range overlayFiles {
			b, err := os.ReadFile(filepath.Join(root, rel))
			if err != nil || len(b) > 20<<20 {
				continue
			}
			var raw struct {
				Nodes []map[string]any `json:"nodes"`
				Edges []map[string]any `json:"edges"`
				Links []map[string]any `json:"links"`
			}
			if json.Unmarshal(b, &raw) != nil {
				continue
			}
			ids := map[string]string{} // overlay node id -> graph node id
			project := filepath.Base(filepath.Clean(root))
			for _, n := range raw.Nodes {
				oid := str(n["id"])
				if oid == "" {
					continue
				}
				if fid, ok := byRel[filepath.ToSlash(oid)]; ok {
					ids[oid] = fid
					continue
				}
				label := firstStr(n, "label", "name", "title")
				if label == "" || concepts >= maxConcepts {
					continue
				}
				cid := "concept:" + project + ":" + oid
				if _, dup := idIndex(g)[cid]; dup {
					ids[oid] = cid
					continue
				}
				g.Nodes = append(g.Nodes, Node{ID: cid, Label: label, Project: project, Ext: ".concept"})
				concepts++
				ids[oid] = cid
			}
			links := append(raw.Edges, raw.Links...)
			for _, e := range links {
				from, to := ids[str(first(e, "source", "from"))], ids[str(first(e, "target", "to"))]
				if from == "" || to == "" || from == to {
					continue
				}
				k := [2]string{from + "\x00" + to, "concept"}
				if !seen[k] {
					seen[k] = true
					g.Edges = append(g.Edges, Edge{from, to, "concept"})
				}
			}
		}
	}
	if concepts > 0 || len(g.Edges) > 0 {
		g.finalize()
	}
	return g
}

func idIndex(g Graph) map[string]bool {
	m := make(map[string]bool, len(g.Nodes))
	for _, n := range g.Nodes {
		m[n.ID] = true
	}
	return m
}

func str(v any) string {
	if s, ok := v.(string); ok {
		return strings.TrimSpace(s)
	}
	return ""
}

func first(m map[string]any, keys ...string) any {
	for _, k := range keys {
		if v, ok := m[k]; ok {
			return v
		}
	}
	return nil
}

func firstStr(m map[string]any, keys ...string) string {
	for _, k := range keys {
		if s := str(m[k]); s != "" {
			return s
		}
	}
	return ""
}
