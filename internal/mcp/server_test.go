package mcp

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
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
	if init["protocolVersion"] != "2025-03-26" || init["serverInfo"].(map[string]any)["name"] != "xerm" {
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

func fakeCall(log *[]string) func(string, any) (json.RawMessage, error) {
	return func(op string, a any) (json.RawMessage, error) {
		b, _ := json.Marshal(a)
		*log = append(*log, op+" "+string(b))
		switch op {
		case "task.list":
			return json.RawMessage(`{"tasks":[{"id":"t1","title":"Fix login","project":"/p","state":"queued","done_when":"tests pass"},{"id":"t2","title":"Old","project":"/p","state":"done"},{"id":"t3","title":"Other","project":"/q","state":"running","progress":"half"}]}`), nil
		case "task.claim":
			return json.RawMessage(`{"title":"Fix login","prompt":"do the thing"}`), nil
		}
		return json.RawMessage(`{}`), nil
	}
}

func TestTaskToolsAreOfferedOnlyWithADaemonAndTalkToIt(t *testing.T) {
	var log []string
	plain := &Server{Root: fixture(t)}
	r := rpc(t, plain, `{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)
	if strings.Contains(string(mustJSON(r[0])), "claim_task") {
		t.Fatal("task tools offered without a daemon")
	}
	s := &Server{Root: fixture(t), NoReport: true, Call: fakeCall(&log)}
	r = rpc(t, s, `{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)
	if !strings.Contains(string(mustJSON(r[0])), "claim_task") || !strings.Contains(string(mustJSON(r[0])), "report_progress") {
		t.Fatalf("tools = %v", r[0])
	}
	out, isErr := call(t, s, "list_tasks", `{"project":"/p"}`)
	if isErr || !strings.Contains(out, "t1  [queued]  Fix login") || strings.Contains(out, "t2") || strings.Contains(out, "t3") || !strings.Contains(out, "done when: tests pass") {
		t.Fatalf("out=%q", out)
	}
	if out, isErr = call(t, s, "claim_task", `{"id":"t1","session_id":"aaaaaaaa-bbbb"}`); isErr || !strings.Contains(out, "do the thing") {
		t.Fatalf("out=%q err=%v", out, isErr)
	}
	if out, isErr = call(t, s, "report_progress", `{"id":"t1","note":"half way","done":true}`); isErr || out != "recorded" {
		t.Fatalf("out=%q err=%v", out, isErr)
	}
	want := []string{`task.claim {"id":"t1","session_id":"aaaaaaaa-bbbb"}`, `task.progress {"done":true,"id":"t1","note":"half way","session_id":""}`}
	if log[len(log)-2] != want[0] || log[len(log)-1] != want[1] {
		t.Fatalf("log = %v", log)
	}
	if _, isErr := call(t, s, "report_progress", `{"id":"t1","note":"  "}`); !isErr {
		t.Fatal("an empty note was accepted")
	}
}

func mustJSON(v any) []byte { b, _ := json.Marshal(v); return b }

func TestNotificationsGetNoReplyAndHugeLinesDoNotEndTheServer(t *testing.T) {
	s := &Server{Root: fixture(t)}
	huge := `{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":"` + strings.Repeat("a", 9<<20) + `"}}`
	r := rpc(t, s,
		`{"jsonrpc":"2.0","method":"tools/call","params":{"name":"graph_overview","arguments":{}}}`, // no id: a notification
		huge,
		`{"jsonrpc":"2.0","id":2,"method":"ping"}`)
	if len(r) != 2 || r[0]["error"] == nil || r[1]["id"].(float64) != 2 { // the oversize line is answered with an error
		t.Fatalf("replies = %v", r)
	}
}

func TestRelativeRootBecomesAbsolute(t *testing.T) {
	root := fixture(t)
	wd, _ := os.Getwd()
	os.Chdir(root)
	defer os.Chdir(wd)
	s := &Server{Root: "."}
	out, isErr := call(t, s, "graph_find", `{"query":"make_customer"}`)
	if isErr || !strings.Contains(out, "app/models.py") || strings.Contains(out, "./") {
		t.Fatalf("out=%q err=%v", out, isErr)
	}
}

func TestOversizeGetsAnErrorAndNotificationsOfAnyKindGetNothing(t *testing.T) {
	var log []string
	s := &Server{Root: fixture(t), NoReport: true, Call: fakeCall(&log)}
	huge := `{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":"` + strings.Repeat("a", 9<<20) + `"}}`
	r := rpc(t, s,
		`{"jsonrpc":"2.0","method":"initialize"}`,
		`{"jsonrpc":"2.0","method":"tools/list"}`,
		`{"jsonrpc":"2.0","method":"tools/call","params":{"name":"claim_task","arguments":{"id":"t1"}}}`,
		huge,
		`{"jsonrpc":"2.0","id":2,"method":"ping"}`)
	if len(r) != 2 || r[0]["error"] == nil || r[1]["id"].(float64) != 2 {
		t.Fatalf("replies = %v", r)
	}
	for _, l := range log {
		if strings.HasPrefix(l, "task.claim") {
			t.Fatal("a notification ran claim_task")
		}
	}
}

func TestHistoryToolsReadEveryAgentsConversationsThroughTheDaemon(t *testing.T) {
	var log []string
	fake := func(op string, a any) (json.RawMessage, error) {
		b, _ := json.Marshal(a)
		log = append(log, op+" "+string(b))
		switch op {
		case "history.list":
			return json.RawMessage(`{"sessions":[{"sid":"ses_1","agent":"opencode","status":"done","title":"Fix login","asked":"fix the login bug","last":"Done: patched auth.py","age":7200,"live":false},{"sid":"aaaa1111-bbbb","agent":"claude","status":"working","title":"x","asked":"y","last":"z","age":30,"live":true}]}`), nil
		case "history.get":
			return json.RawMessage(`{"turns":[{"role":"user","text":"fix the login bug"},{"role":"assistant","text":"Patched auth.py"}]}`), nil
		}
		return json.RawMessage(`{}`), nil
	}
	s := &Server{Root: fixture(t), NoReport: true, Call: fake}
	out, isErr := call(t, s, "project_history", `{}`)
	if isErr || !strings.Contains(out, "ses_1  [opencode, done]  2h ago") || !strings.Contains(out, "(running now)") || !strings.Contains(out, "Done: patched auth.py") {
		t.Fatalf("out=%q", out)
	}
	if !strings.Contains(log[0], `"cwd":"/`) {
		t.Fatalf("log = %v", log)
	}
	out, isErr = call(t, s, "read_conversation", `{"session_id":"ses_1","limit":4}`)
	if isErr || !strings.Contains(out, "[USER]\nfix the login bug") || !strings.Contains(out, "[AGENT]\nPatched auth.py") {
		t.Fatalf("out=%q", out)
	}
	if _, isErr := call(t, s, "read_conversation", `{}`); !isErr {
		t.Fatal("missing id accepted")
	}
}

func TestRememberAndRecallGoThroughTheSharedMemory(t *testing.T) {
	var log []string
	fake := func(op string, a any) (json.RawMessage, error) {
		b, _ := json.Marshal(a)
		log = append(log, op+" "+string(b))
		if op == "memory.recall" {
			return json.RawMessage(`{"notes":[{"agent":"opencode","kind":"decision","text":"Use sqlite for the cache","ts":` + fmt.Sprint(time.Now().Unix()-600) + `}]}`), nil
		}
		return json.RawMessage(`{}`), nil
	}
	t.Setenv("XERM_AGENT", "claude")
	t.Setenv("XERM_SESSION", "sess-1")
	s := &Server{Root: fixture(t), NoReport: true, Call: fake}
	if out, isErr := call(t, s, "remember", `{"text":"cache uses sqlite","kind":"decision","tags":["db"]}`); isErr || out != "saved" {
		t.Fatalf("out=%q", out)
	}
	if !strings.Contains(log[0], `"agent":"claude"`) || !strings.Contains(log[0], `"sid":"sess-1"`) || !strings.Contains(log[0], `"project":"/`) {
		t.Fatalf("log = %v", log)
	}
	call(t, s, "remember", `{"text":"applies everywhere","kind":"fact","everywhere":true}`)
	if !strings.Contains(log[1], `"project":""`) {
		t.Fatalf("everywhere not honoured: %v", log[1])
	}
	out, isErr := call(t, s, "recall", `{"query":"sqlite"}`)
	if isErr || !strings.Contains(out, "[decision · opencode · 10m ago] Use sqlite for the cache") {
		t.Fatalf("out=%q", out)
	}
}

func TestEveryToolCallIsReportedToTheDaemonForTheBoard(t *testing.T) {
	var mu sync.Mutex
	var reports []string
	fake := func(op string, a any) (json.RawMessage, error) {
		mu.Lock()
		defer mu.Unlock()
		b, _ := json.Marshal(a)
		reports = append(reports, op+" "+string(b))
		if op == "task.list" {
			return nil, errors.New("daemon says no")
		}
		return json.RawMessage(`{"tasks":[]}`), nil
	}
	t.Setenv("XERM_AGENT", "opencode")
	s := &Server{Root: fixture(t), Call: fake}
	call(t, s, "list_tasks", `{}`) // fails inside the daemon call
	call(t, s, "graph_overview", `{}`)
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		mu.Lock()
		n := 0
		for _, r := range reports {
			if strings.HasPrefix(r, "mcp.log ") {
				n++
			}
		}
		mu.Unlock()
		if n == 2 {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	mu.Lock()
	defer mu.Unlock()
	all := strings.Join(reports, "\n")
	if !strings.Contains(all, `"tool":"list_tasks"`) || !strings.Contains(all, `"ok":false`) || !strings.Contains(all, "daemon says no") || !strings.Contains(all, `"agent":"opencode"`) || !strings.Contains(all, `"tool":"graph_overview"`) {
		t.Fatalf("reports:\n%s", all)
	}
}

func TestCatalogListsEveryTool(t *testing.T) {
	names := map[string]bool{}
	for _, d := range Catalog() {
		names[d.Name] = true
	}
	for _, want := range []string{"graph_overview", "recall", "remember", "project_history", "read_conversation", "list_tasks", "claim_task"} {
		if !names[want] {
			t.Errorf("catalog lacks %s", want)
		}
	}
}

func TestBrowserToolsGoThroughTheDaemonAndScreenshotsComeBackAsImages(t *testing.T) {
	var mu sync.Mutex
	var seen []string
	fake := func(op string, a any) (json.RawMessage, error) {
		mu.Lock()
		defer mu.Unlock()
		b, _ := json.Marshal(a)
		seen = append(seen, op+" "+string(b))
		m := a.(map[string]any)
		switch m["action"] {
		case "snapshot":
			return json.RawMessage(`"Title\nhttps://x\n\n[1] button \"Go\""`), nil
		case "screenshot":
			return json.RawMessage(`{"png":"QUJD","width":2,"height":2}`), nil
		case "tabs":
			return json.RawMessage(`[{"index":0,"title":"A","url":"https://a","current":true,"loaded":true},{"index":1,"title":"B","url":"https://b","current":false,"loaded":false}]`), nil
		case "open":
			return json.RawMessage(`{"url":"https://x","title":"X"}`), nil
		}
		return nil, errors.New("the user did not allow opencode to use the xerm browser")
	}
	t.Setenv("XERM_AGENT", "opencode")
	s := &Server{Root: fixture(t), NoReport: true, Call: fake}
	if out, e := call(t, s, "browser_snapshot", `{}`); e || !strings.Contains(out, `[1] button "Go"`) {
		t.Fatalf("snapshot = %q %v", out, e)
	}
	if out, e := call(t, s, "browser_tabs", `{}`); e || !strings.Contains(out, "* [0] A  https://a") || !strings.Contains(out, "  [1] B  https://b") {
		t.Fatalf("tabs = %q", out)
	}
	if out, e := call(t, s, "browser_open", `{"url":"x.example"}`); e || !strings.Contains(out, "title: X") {
		t.Fatalf("open = %q", out)
	}
	r := rpc(t, s, `{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"browser_screenshot","arguments":{}}}`)
	b, _ := json.Marshal(r[0])
	if !strings.Contains(string(b), `"type":"image"`) || !strings.Contains(string(b), `"mimeType":"image/png"`) || !strings.Contains(string(b), `"data":"QUJD"`) {
		t.Fatalf("screenshot reply = %s", b)
	}
	if out, e := call(t, s, "browser_eval", `{"script":"1"}`); !e || !strings.Contains(out, "did not allow") {
		t.Fatalf("a refusal must come back as an error: %q %v", out, e)
	}
	if _, e := call(t, s, "browser_navigate", `{"to":"sideways"}`); !e {
		t.Fatal("a bad direction was accepted")
	}
	mu.Lock()
	defer mu.Unlock()
	if !strings.Contains(seen[0], `"agent":"opencode"`) || !strings.Contains(seen[0], `"action":"snapshot"`) {
		t.Fatalf("seen = %v", seen)
	}
}

func TestEveryToolSchemaIsStrictlyValid(t *testing.T) {
	s := &Server{Root: fixture(t), NoReport: true, Call: func(string, any) (json.RawMessage, error) { return nil, nil }}
	for _, tool := range s.tools() {
		raw, _ := json.Marshal(tool["inputSchema"])
		var sch map[string]any
		if err := json.Unmarshal(raw, &sch); err != nil {
			t.Fatal(err)
		}
		if sch["type"] != "object" {
			t.Errorf("%v: type = %v", tool["name"], sch["type"])
		}
		if v, present := sch["required"]; present {
			list, ok := v.([]any)
			if !ok || len(list) == 0 {
				t.Errorf("%v: required must be a non-empty list or absent, got %v", tool["name"], v)
			}
		}
		for k, p := range sch["properties"].(map[string]any) {
			if pm, ok := p.(map[string]any); !ok || pm["type"] == nil {
				t.Errorf("%v.%s has no type", tool["name"], k)
			}
		}
	}
}

func TestCaptureToolsReachTheWindowAndReturnPaths(t *testing.T) {
	var got []string
	fake := func(op string, a any) (json.RawMessage, error) {
		m := a.(map[string]any)
		got = append(got, fmt.Sprint(m["action"], m["args"]))
		switch m["action"] {
		case "capture_screenshot":
			return json.RawMessage(`{"path":"/home/u/Pictures/xerm-captures/s.png","target":"xerm"}`), nil
		case "capture_list":
			return json.RawMessage(`{"files":["/a.png","/b.mp4"]}`), nil
		}
		return nil, errors.New("the user did not allow an agent to capture their screen")
	}
	s := &Server{Root: fixture(t), NoReport: true, Call: fake}
	out, err := s.callTool("capture_screenshot", json.RawMessage(`{"target":"xerm"}`))
	if err != nil || !strings.Contains(out, "path: /home/u/Pictures/xerm-captures/s.png") {
		t.Fatalf("out=%q err=%v", out, err)
	}
	if out, _ := s.callTool("capture_list", nil); !strings.Contains(out, "/b.mp4") {
		t.Fatalf("list = %q", out)
	}
	if _, err := s.callTool("capture_record_start", json.RawMessage(`{"max_seconds":30}`)); err == nil || !strings.Contains(err.Error(), "did not allow") {
		t.Fatalf("a refusal must reach the agent: %v", err)
	}
	names := map[string]bool{}
	for _, tl := range s.tools() {
		names[tl["name"].(string)] = true
	}
	if !names["capture_screenshot"] || !names["capture_record_stop"] {
		t.Fatalf("tools not listed: %v", names)
	}
}
