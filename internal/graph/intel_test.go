package graph

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func repo(t *testing.T) (string, map[string]string) {
	t.Helper()
	root := t.TempDir()
	f := map[string]string{
		"go.mod":                  "module example.com/app\n",
		"cmd/main.go":             "package main\nimport \"example.com/app/internal/store\"\nfunc main() {\n\tstore.OpenDatabase()\n}\n",
		"internal/store/store.go": "package store\n\ntype Store struct{}\n\nfunc OpenDatabase() *Store { return nil }\n\nfunc (s *Store) Close() {}\n",
		"internal/util/util.go":   "package util\n\nfunc Slugify(s string) string { return s }\n",
		"app/models.py":           "class User:\n    def save(self):\n        pass\n\ndef make_user():\n    pass\n",
		"app/views.py":            "from app import models\n\ndef show():\n    return models.make_user()\n",
		"web/api.ts":              "export function fetchUsers() {}\nexport class Client {}\nexport const parse = (x) => x;\n",
		"README.md":               "# My App\n\n## Install\n\nSee [views](app/views.py).\n",
	}
	for rel, body := range f {
		p := filepath.Join(root, rel)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(body), 0o644)
	}
	return root, f
}

func symbols(g Graph, rel string) map[string]string {
	out := map[string]string{}
	for _, n := range g.Nodes {
		if n.Label == rel {
			for _, s := range n.Symbols {
				out[s.Name] = s.Kind
			}
		}
	}
	return out
}

func TestSymbolsPerLanguageWithLineNumbers(t *testing.T) {
	root, _ := repo(t)
	g := Scan([]string{root}, nil, 100)
	if s := symbols(g, "internal/store/store.go"); s["Store"] != "type" || s["OpenDatabase"] != "func" || s["Close"] != "method" {
		t.Fatalf("go symbols = %v", s)
	}
	if s := symbols(g, "app/models.py"); s["User"] != "class" || s["save"] != "method" || s["make_user"] != "func" {
		t.Fatalf("py symbols = %v", s)
	}
	if s := symbols(g, "web/api.ts"); s["fetchUsers"] != "func" || s["Client"] != "class" || s["parse"] != "func" {
		t.Fatalf("ts symbols = %v", s)
	}
	if s := symbols(g, "README.md"); s["My App"] != "heading" || s["Install"] != "heading" {
		t.Fatalf("md symbols = %v", s)
	}
	for _, n := range g.Nodes {
		if n.Label == "internal/store/store.go" {
			for _, s := range n.Symbols {
				if s.Name == "OpenDatabase" && s.Line != 5 {
					t.Fatalf("line = %d, want 5", s.Line)
				}
			}
		}
	}
}

func TestUsesEdgesFollowUniqueSymbolNames(t *testing.T) {
	root, _ := repo(t)
	g := Scan([]string{root}, nil, 100)
	main, store := filepath.Join(root, "cmd/main.go"), filepath.Join(root, "internal/store/store.go")
	if !has(g, main, store, "uses") {
		t.Fatalf("main.go must use OpenDatabase from store.go: %+v", g.Edges)
	}
	views, models := filepath.Join(root, "app/views.py"), filepath.Join(root, "app/models.py")
	if !has(g, views, models, "uses") {
		t.Fatalf("views.py uses make_user from models.py")
	}
	util := filepath.Join(root, "internal/util/util.go")
	for _, e := range g.Edges {
		if e.Kind == "uses" && (e.To == util || e.From == util) {
			t.Fatalf("an unrelated file got a uses edge: %+v", e)
		}
	}
}

func TestCommonShortNamesNeverCreateUsesEdges(t *testing.T) {
	root := t.TempDir()
	a := put(t, root, "a.py", "def run():\n    pass\n")
	put(t, root, "b.py", "x = run()\n")
	g := Scan([]string{root}, nil, 100)
	if has(g, filepath.Join(root, "b.py"), a, "uses") {
		t.Fatal("a 3-letter name is too ambiguous to link on")
	}
}

func TestCommunitiesAndCentrality(t *testing.T) {
	root, _ := repo(t)
	g := Scan([]string{root}, nil, 100)
	if len(g.Communities) < 2 {
		t.Fatalf("communities = %+v", g.Communities)
	}
	var total int
	for _, c := range g.Communities {
		total += c.Size
		if c.Name == "" || c.Size == 0 {
			t.Fatalf("empty community: %+v", c)
		}
	}
	if total != len(g.Nodes) {
		t.Fatalf("communities cover %d of %d nodes", total, len(g.Nodes))
	}
	byLabel := map[string]Node{}
	for _, n := range g.Nodes {
		byLabel[n.Label] = n
	}
	if byLabel["internal/store/store.go"].Degree < 1 || byLabel["internal/util/util.go"].Degree != 0 {
		t.Fatalf("degrees: store=%d util=%d", byLabel["internal/store/store.go"].Degree, byLabel["internal/util/util.go"].Degree)
	}
	g2 := Scan([]string{root}, nil, 100)
	for i := range g.Nodes {
		if g.Nodes[i].Community != g2.Nodes[i].Community {
			t.Fatal("communities are not deterministic")
		}
	}
}

func TestQueriesNeighborsPathImpactFind(t *testing.T) {
	root, _ := repo(t)
	g := Scan([]string{root}, nil, 100)
	q := NewQuery(g)
	store := filepath.Join(root, "internal/store/store.go")
	main := filepath.Join(root, "cmd/main.go")
	in, out := q.Neighbors(store)
	if len(in) == 0 || in[0].Other != main {
		t.Fatalf("in = %+v out = %+v", in, out)
	}
	p := q.Path(main, store)
	if len(p) < 2 || p[0] != main || p[len(p)-1] != store {
		t.Fatalf("path = %v", p)
	}
	if len(q.Path(main, filepath.Join(root, "web/api.ts"))) != 0 {
		t.Fatal("no path expected between unconnected files")
	}
	imp := q.Impact(store, 3)
	if len(imp) != 1 || imp[0] != main {
		t.Fatalf("impact = %v", imp)
	}
	res := q.Find("opendatabase", 5)
	if len(res) == 0 || !strings.HasSuffix(res[0].File, "store.go") || res[0].Line != 5 {
		t.Fatalf("find = %+v", res)
	}
	if o := q.Overview(5); !strings.Contains(o, "app") || !strings.Contains(o, "central") {
		t.Fatalf("overview = %q", o)
	}
}

func TestUsesNeedAnImportOrSamePackageNotJustTheWord(t *testing.T) {
	root := t.TempDir()
	put(t, root, "go.mod", "module example.com/app\n")
	def := put(t, root, "internal/payments/payments.go", "package payments\n\nfunc ProcessRefund() {}\n")
	// mentions the name but never imports the package: not a dependency
	put(t, root, "internal/report/report.go", "package report\n\nfunc Build() { ProcessRefund() }\n")
	// imports the package: a dependency
	user := put(t, root, "cmd/main.go", "package main\nimport \"example.com/app/internal/payments\"\nfunc main() { payments.ProcessRefund() }\n")
	// same package, no import needed
	same := put(t, root, "internal/payments/other.go", "package payments\n\nfunc other() { ProcessRefund() }\n")
	g := Scan([]string{root}, nil, 100)
	if has(g, filepath.Join(root, "internal/report/report.go"), def, "uses") {
		t.Fatal("a file that never imports the package must not 'use' it")
	}
	if !has(g, user, def, "uses") || !has(g, same, def, "uses") {
		t.Fatalf("missing real dependencies: %+v", g.Edges)
	}
}

func TestNamesInCommentsAndStringsDoNotCreateEdges(t *testing.T) {
	root := t.TempDir()
	put(t, root, "go.mod", "module example.com/app\n")
	def := put(t, root, "internal/payments/payments.go", "package payments\n\nfunc ProcessRefund() {}\n")
	mention := put(t, root, "internal/payments/doc.go", "package payments\n\n// ProcessRefund is documented here.\nvar msg = \"call ProcessRefund later\"\n/* ProcessRefund */\n")
	g := Scan([]string{root}, nil, 100)
	if has(g, mention, def, "uses") {
		t.Fatal("comments and strings are not code")
	}
}

func TestMarkdownNeverCreatesUsesEdges(t *testing.T) {
	root := t.TempDir()
	def := put(t, root, "pay.py", "def process_refund():\n    pass\n")
	md := put(t, root, "NOTES.md", "We should call process_refund soon.\n")
	g := Scan([]string{root}, nil, 100)
	if has(g, md, def, "uses") {
		t.Fatal("prose is not a dependency")
	}
}

func TestImpactStaysSmallOnADenseLookingRepo(t *testing.T) {
	root := t.TempDir()
	put(t, root, "go.mod", "module example.com/app\n")
	put(t, root, "internal/accounts/accounts.go", "package accounts\n\ntype Account struct{}\n\nfunc (s *Store) List() []Account { return nil }\n\ntype Store struct{}\n")
	for _, d := range []string{"a", "b", "c", "d", "e"} {
		put(t, root, "internal/"+d+"/"+d+".go", "package "+d+"\n\n// Account list helper, see accounts\nfunc Do"+strings.ToUpper(d)+"Thing() {}\n")
	}
	g := Scan([]string{root}, nil, 100)
	imp := NewQuery(g).Impact(filepath.Join(root, "internal/accounts/accounts.go"), 3)
	if len(imp) != 0 {
		t.Fatalf("nothing imports accounts, impact = %v", imp)
	}
}
