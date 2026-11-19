// Package graph builds the file map: nodes are files in the user's projects; edges are markdown links and
// [[wikilinks]], imports (Python, JS/TS, Go), and files edited together in an agent session.
package graph

import (
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// Node is one file.
type Node struct {
	ID        string   `json:"id"`      // absolute path
	Label     string   `json:"label"`   // path relative to its project
	Project   string   `json:"project"` // project directory name
	Ext       string   `json:"ext"`
	Symbols   []Symbol `json:"symbols,omitempty"`
	Degree    int      `json:"degree"`
	Community int      `json:"community"`
}

// Edge connects two nodes.
type Edge struct {
	From string `json:"from"`
	To   string `json:"to"`
	Kind string `json:"kind"` // link | import | edited
}

// Graph is the scan result.
type Graph struct {
	Nodes       []Node      `json:"nodes"`
	Edges       []Edge      `json:"edges"`
	Truncated   bool        `json:"truncated"`
	Communities []Community `json:"communities"`
}

var skipDirs = map[string]bool{"node_modules": true, ".git": true, "__pycache__": true, "venv": true, ".venv": true,
	"dist": true, "build": true, "target": true, ".next": true, ".cache": true, "vendor": true, ".idea": true, ".tox": true}

var codeExt = map[string]bool{".md": true, ".py": true, ".js": true, ".jsx": true, ".ts": true, ".tsx": true, ".go": true,
	".rs": true, ".sh": true, ".html": true, ".css": true, ".json": true, ".yml": true, ".yaml": true, ".toml": true}

const maxFileBytes = 256 << 10

// readable are the file types whose content is scanned for symbols and edges.
var readable = map[string]bool{".md": true, ".py": true, ".js": true, ".jsx": true, ".ts": true, ".tsx": true, ".go": true}

type ignore struct{ pats []string }

func loadIgnore(root string) ignore {
	b, err := os.ReadFile(filepath.Join(root, ".gitignore"))
	if err != nil {
		return ignore{}
	}
	var ig ignore
	for _, l := range strings.Split(string(b), "\n") {
		l = strings.TrimSpace(l)
		if l != "" && !strings.HasPrefix(l, "#") && !strings.HasPrefix(l, "!") {
			ig.pats = append(ig.pats, l)
		}
	}
	return ig
}

// matches handles the common .gitignore forms: names, dir/, *.ext, and /anchored paths.
func (ig ignore) matches(rel string, isDir bool) bool {
	base := filepath.Base(rel)
	for _, p := range ig.pats {
		dirOnly := strings.HasSuffix(p, "/")
		p = strings.Trim(p, "/")
		if dirOnly && !isDir {
			// a dir pattern also ignores everything below it
			if strings.HasPrefix(rel, p+"/") || strings.Contains(rel, "/"+p+"/") {
				return true
			}
			continue
		}
		if ok, _ := filepath.Match(p, base); ok {
			return true
		}
		if ok, _ := filepath.Match(p, rel); ok {
			return true
		}
	}
	return false
}

type fileInfo struct {
	root, path string
}

// Scan walks roots and builds the graph. edits are sets of absolute paths edited in one session.
func Scan(roots []string, edits [][]string, maxNodes int) Graph {
	var g Graph
	nodes := map[string]Node{}
	var files []fileInfo
walk:
	for _, root := range roots {
		root = filepath.Clean(root)
		ig := loadIgnore(root)
		var paths []string
		remaining := maxNodes - len(nodes)
		_ = filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
			if err != nil {
				return nil
			}
			if p == root {
				return nil
			}
			rel, _ := filepath.Rel(root, p)
			if d.IsDir() {
				if skipDirs[d.Name()] || strings.HasPrefix(d.Name(), ".") || ig.matches(rel, true) {
					return filepath.SkipDir
				}
				return nil
			}
			// regular files only: no symlinks (they may point outside the project) and no pipes or sockets
			if !d.Type().IsRegular() || !codeExt[strings.ToLower(filepath.Ext(p))] || ig.matches(rel, false) {
				return nil
			}
			paths = append(paths, p)
			if len(paths) > remaining { // one over the cap is enough to know it is truncated
				return filepath.SkipAll
			}
			return nil
		})
		sort.Strings(paths)
		for _, p := range paths {
			if len(nodes) >= maxNodes {
				g.Truncated = true
				break walk
			}
			rel, _ := filepath.Rel(root, p)
			nodes[p] = Node{ID: p, Label: filepath.ToSlash(rel), Project: filepath.Base(root), Ext: strings.ToLower(filepath.Ext(p))}
			files = append(files, fileInfo{root, p})
		}
	}
	seen := map[[2]string]bool{}
	add := func(from, to, kind string) {
		if from == to || nodes[to].ID == "" {
			return
		}
		k := [2]string{from + "\x00" + to, kind}
		if kind == "edited" && from > to {
			k = [2]string{to + "\x00" + from, kind}
		}
		if seen[k] {
			return
		}
		seen[k] = true
		g.Edges = append(g.Edges, Edge{from, to, kind})
	}
	byBase := map[string][]string{} // lowercase base name without extension -> node ids
	for id, n := range nodes {
		b := strings.ToLower(strings.TrimSuffix(filepath.Base(n.Label), n.Ext))
		byBase[b] = append(byBase[b], id)
	}
	for _, v := range byBase {
		sort.Strings(v)
	}
	goMods := map[string]string{} // root -> module path
	for _, r := range roots {
		if b, err := os.ReadFile(filepath.Join(r, "go.mod")); err == nil {
			if m := goModRe.FindSubmatch(b); m != nil {
				goMods[filepath.Clean(r)] = string(m[1])
			}
		}
	}
	srcs := map[string]string{}
	budget := 48 << 20 // total source text kept in memory for the whole scan
	for _, f := range files {
		if !readable[nodes[f.path].Ext] || budget <= 0 {
			continue // data and config files are nodes, but their content is never read
		}
		data, err := readCapped(f.path)
		if err != nil {
			continue
		}
		budget -= len(data)
		src := string(data)
		srcs[f.path] = src
		if n := nodes[f.path]; true {
			n.Symbols = extractSymbols(n.Ext, src)
			nodes[f.path] = n
		}
		switch strings.ToLower(filepath.Ext(f.path)) {
		case ".md":
			scanMarkdown(f, src, nodes, byBase, add)
		case ".py":
			scanPython(f, src, nodes, add)
		case ".js", ".jsx", ".ts", ".tsx":
			scanJS(f, src, nodes, add)
		case ".go":
			scanGo(f, src, nodes, goMods, add)
		}
	}
	imports := map[string]map[string]bool{}
	for _, e := range g.Edges {
		if e.Kind == "import" {
			if imports[e.From] == nil {
				imports[e.From] = map[string]bool{}
			}
			imports[e.From][e.To] = true
		}
	}
	addUses(files, nodes, srcs, imports, add)
	for _, set := range edits {
		var in []string
		for _, p := range set {
			if _, ok := nodes[p]; ok {
				in = append(in, p)
			}
		}
		sort.Strings(in)
		if len(in) > 12 {
			in = in[:12]
		}
		for i := range in {
			for j := i + 1; j < len(in); j++ {
				add(in[i], in[j], "edited")
			}
		}
	}
	for _, f := range files {
		g.Nodes = append(g.Nodes, nodes[f.path])
	}
	g.finalize()
	return g
}

func readCapped(p string) ([]byte, error) {
	f, err := os.Open(p)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil || !fi.Mode().IsRegular() {
		return nil, os.ErrInvalid
	}
	n := fi.Size()
	if n > maxFileBytes {
		n = maxFileBytes
	}
	buf := make([]byte, n)
	m, _ := io.ReadFull(f, buf)
	return buf[:m], nil
}

var (
	mdLinkRe = regexp.MustCompile(`\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)`)
	wikiRe   = regexp.MustCompile(`\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]`)
	pyFromRe = regexp.MustCompile(`(?m)^\s*from\s+(\.*[\w.]*)\s+import\s+([\w, *]+)`)
	pyImpRe  = regexp.MustCompile(`(?m)^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)`)
	jsRe     = regexp.MustCompile(`(?:from\s+|require\(\s*|import\(\s*|import\s+)['"](\.{1,2}/[^'"]+)['"]`)
	goModRe  = regexp.MustCompile(`(?m)^module\s+(\S+)`)
	goImpRe  = regexp.MustCompile(`"([^"\s]+)"`)
)

func scanMarkdown(f fileInfo, src string, nodes map[string]Node, byBase map[string][]string, add func(a, b, k string)) {
	for _, m := range mdLinkRe.FindAllStringSubmatch(src, -1) {
		t := m[1]
		if strings.Contains(t, "://") || strings.HasPrefix(t, "mailto:") {
			continue
		}
		p := filepath.Clean(filepath.Join(filepath.Dir(f.path), t))
		for _, cand := range []string{p, p + ".md"} {
			if _, ok := nodes[cand]; ok {
				add(f.path, cand, "link")
				break
			}
		}
	}
	for _, m := range wikiRe.FindAllStringSubmatch(src, -1) {
		name := strings.ToLower(strings.TrimSpace(strings.TrimSuffix(m[1], ".md")))
		for _, id := range byBase[name] {
			if nodes[id].Ext == ".md" && strings.HasPrefix(id, f.root) {
				add(f.path, id, "link")
				break
			}
		}
	}
}

func pyResolve(f fileInfo, mod string, nodes map[string]Node) string {
	base := f.root
	if strings.HasPrefix(mod, ".") {
		base = filepath.Dir(f.path)
		for strings.HasPrefix(mod, ".") {
			mod = mod[1:]
			if len(mod) > 0 && mod[0] != '.' {
				break
			}
			if !strings.HasPrefix(mod, ".") {
				break
			}
			base = filepath.Dir(base)
		}
	}
	rel := filepath.FromSlash(strings.ReplaceAll(mod, ".", "/"))
	for _, c := range []string{filepath.Join(base, rel) + ".py", filepath.Join(base, rel, "__init__.py")} {
		if _, ok := nodes[c]; ok {
			return c
		}
	}
	return ""
}

func scanPython(f fileInfo, src string, nodes map[string]Node, add func(a, b, k string)) {
	for _, m := range pyFromRe.FindAllStringSubmatch(src, -1) {
		if t := pyResolve(f, m[1], nodes); t != "" {
			add(f.path, t, "import")
		}
		for _, name := range strings.Split(m[2], ",") { // "from pkg import module"
			name = strings.TrimSpace(name)
			if name != "" && name != "*" && !strings.HasPrefix(m[1], ".") {
				if t := pyResolve(f, m[1]+"."+name, nodes); t != "" {
					add(f.path, t, "import")
				}
			}
		}
	}
	for _, m := range pyImpRe.FindAllStringSubmatch(src, -1) {
		for _, mod := range strings.Split(m[1], ",") {
			if t := pyResolve(f, strings.TrimSpace(mod), nodes); t != "" {
				add(f.path, t, "import")
			}
		}
	}
}

func scanJS(f fileInfo, src string, nodes map[string]Node, add func(a, b, k string)) {
	exts := []string{"", ".ts", ".tsx", ".js", ".jsx", ".json", "/index.ts", "/index.tsx", "/index.js"}
	for _, m := range jsRe.FindAllStringSubmatch(src, -1) {
		p := filepath.Clean(filepath.Join(filepath.Dir(f.path), m[1]))
		for _, e := range exts {
			if _, ok := nodes[p+e]; ok {
				add(f.path, p+e, "import")
				break
			}
		}
	}
}

func scanGo(f fileInfo, src string, nodes map[string]Node, mods map[string]string, add func(a, b, k string)) {
	mod := mods[filepath.Clean(f.root)]
	if mod == "" {
		return
	}
	for _, m := range goImpRe.FindAllStringSubmatch(src, -1) {
		if !strings.HasPrefix(m[1], mod+"/") {
			continue
		}
		dir := filepath.Join(f.root, filepath.FromSlash(strings.TrimPrefix(m[1], mod+"/")))
		n := 0
		var ids []string
		for id := range nodes {
			if filepath.Dir(id) == dir && strings.HasSuffix(id, ".go") && !strings.HasSuffix(id, "_test.go") {
				ids = append(ids, id)
			}
		}
		sort.Strings(ids)
		for _, id := range ids {
			if n++; n > 5 {
				break
			}
			add(f.path, id, "import")
		}
	}
}
