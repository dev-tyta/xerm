package mcp

import (
	"bufio"
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func fixture(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	for rel, body := range map[string]string{
		"app/models.py": "class Customer:\n    pass\n\ndef make_customer():\n    pass\n",
		"app/views.py":  "from app import models\n\ndef show():\n    return models.make_customer()\n",
		"lonely.py":     "def alone_function():\n    pass\n",
	} {
		p := filepath.Join(root, rel)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(body), 0o644)
	}
	return root
}

func rpc(t *testing.T, s *Server, msgs ...string) []map[string]any {
	t.Helper()
	var out bytes.Buffer
	if err := s.Serve(strings.NewReader(strings.Join(msgs, "\n")+"\n"), &out); err != nil {
		t.Fatal(err)
	}
	var res []map[string]any
	sc := bufio.NewScanner(&out)
	sc.Buffer(make([]byte, 1<<20), 1<<24)
	for sc.Scan() {
		var m map[string]any
		if err := json.Unmarshal(sc.Bytes(), &m); err != nil {
			t.Fatalf("bad json line %q", sc.Text())
		}
		res = append(res, m)
	}
	return res
}

func call(t *testing.T, s *Server, tool, args string) (string, bool) {
	t.Helper()
	r := rpc(t, s, `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"`+tool+`","arguments":`+args+`}}`)
	if len(r) != 1 {
		t.Fatalf("responses = %v", r)
	}
	res := r[0]["result"].(map[string]any)
	txt := res["content"].([]any)[0].(map[string]any)["text"].(string)
	isErr, _ := res["isError"].(bool)
	return txt, isErr
}

func TestInitializeAndToolsList(t *testing.T) {
	s := &Server{Root: fixture(t)}
	r := rpc(t, s,
		`{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"claude","version":"1"}}}`,
		`{"jsonrpc":"2.0","method":"notifications/initialized"}`,
		`{"jsonrpc":"2.0","id":2,"method":"tools/list"}`,
		`{"jsonrpc":"2.0","id":3,"method":"ping"}`)
	if len(r) != 3 { // the notification gets no reply
		t.Fatalf("responses = %d: %v", len(r), r)
	}
	init := r[0]["result"].(map[string]any)
	if init["protocolVersion"] != "2025-03-26" || init["serverInfo"].(map[string]any)["name"] != "xerm-graph" {
		t.Fatalf("init = %v", init)
	}
	var names []string
	for _, tl := range r[1]["result"].(map[string]any)["tools"].([]any) {
		m := tl.(map[string]any)
		names = append(names, m["name"].(string))
		if m["inputSchema"] == nil || m["description"] == "" {
			t.Fatalf("tool without schema or description: %v", m)
		}
	}
	for _, want := range []string{"graph_overview", "graph_find", "graph_symbols", "graph_neighbors", "graph_impact", "graph_path"} {
		if !strings.Contains(strings.Join(names, ","), want) {
			t.Fatalf("missing tool %s in %v", want, names)
		}
	}
}

func TestToolsAnswerFromTheGraph(t *testing.T) {
	s := &Server{Root: fixture(t)}
	if txt, isErr := call(t, s, "graph_find", `{"query":"make_customer"}`); isErr || !strings.Contains(txt, "app/models.py:4") {
		t.Fatalf("find = %q", txt)
	}
	if txt, _ := call(t, s, "graph_symbols", `{"file":"app/models.py"}`); !strings.Contains(txt, "Customer") || !strings.Contains(txt, "class") {
		t.Fatalf("symbols = %q", txt)
	}
	if txt, _ := call(t, s, "graph_neighbors", `{"file":"app/models.py"}`); !strings.Contains(txt, "views.py") {
		t.Fatalf("neighbors = %q", txt)
	}
	if txt, _ := call(t, s, "graph_impact", `{"file":"app/models.py"}`); !strings.Contains(txt, "app/views.py") {
		t.Fatalf("impact = %q", txt)
	}
	if txt, _ := call(t, s, "graph_path", `{"from":"app/views.py","to":"app/models.py"}`); !strings.Contains(txt, "views.py") || !strings.Contains(txt, "models.py") {
		t.Fatalf("path = %q", txt)
	}
	if txt, _ := call(t, s, "graph_path", `{"from":"app/views.py","to":"lonely.py"}`); !strings.Contains(strings.ToLower(txt), "no path") {
		t.Fatalf("path to unconnected = %q", txt)
	}
	if txt, _ := call(t, s, "graph_overview", `{}`); !strings.Contains(txt, "files") {
		t.Fatalf("overview = %q", txt)
	}
}

func TestErrorsAreToolErrorsNotProtocolErrors(t *testing.T) {
	s := &Server{Root: fixture(t)}
	if txt, isErr := call(t, s, "graph_symbols", `{"file":"nope.py"}`); !isErr || !strings.Contains(txt, "not found") {
		t.Fatalf("unknown file = %q %v", txt, isErr)
	}
	if _, isErr := call(t, s, "graph_find", `{}`); !isErr {
		t.Fatal("missing query must be a tool error")
	}
	r := rpc(t, s, `{"jsonrpc":"2.0","id":9,"method":"nope/nothing"}`)
	if r[0]["error"] == nil {
		t.Fatalf("unknown method must be a JSON-RPC error: %v", r[0])
	}
	r = rpc(t, s, `{not json`)
	if len(r) != 1 || r[0]["error"] == nil {
		t.Fatalf("bad JSON must be answered with a parse error: %v", r)
	}
}

func TestRefusesToMapHomeOrRoot(t *testing.T) {
	home, _ := os.UserHomeDir()
	for _, root := range []string{"/", home} {
		s := &Server{Root: root}
		if txt, isErr := call(t, s, "graph_overview", `{}`); !isErr || !strings.Contains(txt, "too broad") {
			t.Fatalf("root %q: %q %v", root, txt, isErr)
		}
	}
}

func TestAmbiguousFileNamesAreReportedNotGuessed(t *testing.T) {
	root := t.TempDir()
	for _, rel := range []string{"a/util.py", "b/util.py"} {
		os.MkdirAll(filepath.Join(root, filepath.Dir(rel)), 0o755)
		os.WriteFile(filepath.Join(root, rel), []byte("def helper_function():\n    pass\n"), 0o644)
	}
	s := &Server{Root: root}
	if txt, isErr := call(t, s, "graph_symbols", `{"file":"util.py"}`); !isErr || !strings.Contains(txt, "ambiguous") {
		t.Fatalf("ambiguous = %q %v", txt, isErr)
	}
}
