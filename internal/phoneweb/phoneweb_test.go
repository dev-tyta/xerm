package phoneweb

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"xerm/internal/approve"
	"xerm/internal/session"
)

type fake struct {
	mu    sync.Mutex
	sent  []string
	appr  []string
	notes []string
	class approve.Class
	cmd   string
}

func (f *fake) Views() []session.View {
	return []session.View{{SID: "s1", Project: "clipxt", Status: session.Waiting, Now: &session.Pending{Summary: "Read x.png"}, Text: "hello"}}
}

func (f *fake) Handle(op string, raw json.RawMessage) (any, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	var a struct{ SID, Text, Expect, Mode string }
	json.Unmarshal(raw, &a)
	switch op {
	case "inspect":
		return approve.Inspection{OK: true, Class: f.class, Prompt: approve.Prompt{Tool: "Bash command", Command: f.cmd}}, nil
	case "send":
		f.sent = append(f.sent, a.SID+":"+a.Text)
		return map[string]bool{"sent": true}, nil
	case "memory.add":
		f.notes = append(f.notes, string(raw))
		return map[string]bool{"ok": true}, nil
	case "task.list":
		return map[string]any{"tasks": []map[string]string{{"id": "t1", "title": "Fix build", "project": "/home/u/app", "state": "queued"}}}, nil
	case "approve":
		f.appr = append(f.appr, a.Expect+"/"+a.Mode)
		return map[string]bool{"Sent": true}, nil
	}
	return nil, nil
}

func newServer(t *testing.T) (*Server, *fake, http.Handler) {
	f := &fake{cmd: "ls -la"}
	s := &Server{B: f, StatePath: filepath.Join(t.TempDir(), "p.json"), AuditPath: filepath.Join(t.TempDir(), "a.jsonl")}
	return s, f, s.Handler()
}

func do(h http.Handler, method, path, body string, cookie *http.Cookie, post bool) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Host = "127.0.0.1:8787"
	if post {
		r.Header.Set("X-Xerm", "1")
	}
	if cookie != nil {
		r.AddCookie(cookie)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	return w
}

func pairNow(t *testing.T, s *Server, h http.Handler) *http.Cookie {
	t.Helper()
	code, _ := s.NewPairCode()
	w := do(h, "POST", "/api/pair", `{"code":"`+code+`","label":"Pixel"}`, nil, true)
	if w.Code != 200 {
		t.Fatalf("pair = %d %s", w.Code, w.Body)
	}
	for _, c := range w.Result().Cookies() {
		if c.Name == cookieName {
			if !c.HttpOnly || c.SameSite != http.SameSiteStrictMode {
				t.Fatalf("cookie flags: %+v", c)
			}
			return c
		}
	}
	t.Fatal("no cookie")
	return nil
}

func TestNothingWorksWithoutPairingAndTheHeader(t *testing.T) {
	_, _, h := newServer(t)
	if w := do(h, "GET", "/api/agents", "", nil, false); w.Code != 401 {
		t.Fatalf("agents without a cookie = %d", w.Code)
	}
	if w := do(h, "POST", "/api/pair", `{}`, nil, false); w.Code != 403 {
		t.Fatalf("post without the header = %d", w.Code)
	}
	r := httptest.NewRequest("GET", "/", nil)
	r.Host = "evil.example.com"
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	if w.Code != 421 {
		t.Fatalf("a foreign Host = %d (rebinding protection)", w.Code)
	}
	if page := do(h, "GET", "/", "", nil, false); page.Code != 200 || !strings.Contains(page.Header().Get("Content-Security-Policy"), "default-src 'none'") {
		t.Fatalf("page = %d csp=%q", page.Code, page.Header().Get("Content-Security-Policy"))
	}
}

func TestPairingCodeWorksOnceAndWrongCodesLockOut(t *testing.T) {
	s, _, h := newServer(t)
	code, _ := s.NewPairCode()
	if w := do(h, "POST", "/api/pair", `{"code":"`+code+`"}`, nil, true); w.Code != 200 {
		t.Fatal("first use failed")
	}
	if w := do(h, "POST", "/api/pair", `{"code":"`+code+`"}`, nil, true); w.Code != 403 {
		t.Fatalf("a used code worked again: %d", w.Code)
	}
	s.NewPairCode()
	for i := 0; i < maxFails; i++ {
		do(h, "POST", "/api/pair", `{"code":"00000000"}`, nil, true)
	}
	good, _ := s.NewPairCode()
	if w := do(h, "POST", "/api/pair", `{"code":"`+good+`"}`, nil, true); w.Code != 429 {
		t.Fatalf("after %d wrong codes the right one gave %d, want locked out", maxFails, w.Code)
	}
}

func TestExpiredCodeIsRefused(t *testing.T) {
	s, _, h := newServer(t)
	now := time.Unix(1000, 0)
	s.now = func() time.Time { return now }
	code, _ := s.NewPairCode()
	now = now.Add(pairTTL + time.Second)
	if w := do(h, "POST", "/api/pair", `{"code":"`+code+`"}`, nil, true); w.Code != 403 {
		t.Fatalf("expired code = %d", w.Code)
	}
}

func TestPromptNeedsAConfirmAndSendsOnce(t *testing.T) {
	s, f, h := newServer(t)
	ck := pairNow(t, s, h)
	w := do(h, "POST", "/api/prompt", `{"sid":"s1","text":"run the tests"}`, ck, true)
	var st struct{ ID string }
	json.Unmarshal(w.Body.Bytes(), &st)
	if len(f.sent) != 0 || st.ID == "" {
		t.Fatalf("staged prompt reached the agent early: %v id=%q", f.sent, st.ID)
	}
	if w := do(h, "POST", "/api/confirm", `{"id":"`+st.ID+`"}`, ck, true); w.Code != 200 || len(f.sent) != 1 || f.sent[0] != "s1:run the tests" {
		t.Fatalf("confirm = %d sent=%v", w.Code, f.sent)
	}
	if w := do(h, "POST", "/api/confirm", `{"id":"`+st.ID+`"}`, ck, true); w.Code != 410 || len(f.sent) != 1 {
		t.Fatalf("the same confirm twice = %d sent=%v", w.Code, f.sent)
	}
	if w := do(h, "POST", "/api/prompt", `{"sid":"s1","text":"   "}`, ck, true); w.Code != 400 {
		t.Fatalf("empty prompt = %d", w.Code)
	}
}

func TestApproveRefusesDestructiveAndChangedPromptsAndIsAudited(t *testing.T) {
	s, f, h := newServer(t)
	ck := pairNow(t, s, h)
	f.class, f.cmd = approve.Destructive, "rm -rf build"
	if w := do(h, "POST", "/api/approve", `{"sid":"s1","expect":"rm -rf build"}`, ck, true); w.Code != 403 || len(f.appr) != 0 {
		t.Fatalf("destructive approve = %d %v", w.Code, f.appr)
	}
	f.class, f.cmd = approve.Normal, "ls -la"
	if w := do(h, "POST", "/api/approve", `{"sid":"s1","expect":"cat secrets"}`, ck, true); w.Code != 409 || len(f.appr) != 0 {
		t.Fatalf("approving a prompt that changed = %d %v", w.Code, f.appr)
	}
	if w := do(h, "POST", "/api/approve", `{"sid":"s1","expect":"ls -la"}`, ck, true); w.Code != 200 || len(f.appr) != 1 || f.appr[0] != "ls -la/single" {
		t.Fatalf("normal approve = %d %v", w.Code, f.appr)
	}
	b, _ := os.ReadFile(s.AuditPath)
	for _, want := range []string{`"paired"`, `"approve-refused"`, `"approved"`} {
		if !bytes.Contains(b, []byte(want)) {
			t.Fatalf("audit log lacks %s:\n%s", want, b)
		}
	}
}

func TestAgentsListShowsThePendingPromptAndRevokeLocksOut(t *testing.T) {
	s, _, h := newServer(t)
	ck := pairNow(t, s, h)
	w := do(h, "GET", "/api/agents", "", ck, false)
	var list []agentOut
	json.Unmarshal(w.Body.Bytes(), &list)
	if len(list) != 1 || list[0].Project != "clipxt" || list[0].Prompt == nil || list[0].Prompt.Command != "ls -la" || list[0].Now != "Read x.png" {
		t.Fatalf("agents = %s", w.Body)
	}
	if s.Revoke() != 1 {
		t.Fatal("revoke count")
	}
	if w := do(h, "GET", "/api/agents", "", ck, false); w.Code != 401 {
		t.Fatalf("a revoked phone still works: %d", w.Code)
	}
}

func TestNoteIsSavedAsAPhoneNoteAndTasksAreReadOnly(t *testing.T) {
	s, f, h := newServer(t)
	ck := pairNow(t, s, h)
	if w := do(h, "POST", "/api/note", `{"text":"never run migrations on prod","kind":"warning"}`, ck, true); w.Code != 200 || len(f.notes) != 1 ||
		!strings.Contains(f.notes[0], `"agent":"phone"`) || !strings.Contains(f.notes[0], `"kind":"warning"`) {
		t.Fatalf("note = %d %v", w.Code, f.notes)
	}
	if w := do(h, "POST", "/api/note", `{"text":"x","kind":"bogus"}`, ck, true); w.Code != 200 || !strings.Contains(f.notes[1], `"kind":"fact"`) {
		t.Fatalf("an unknown kind should become a plain note: %v", f.notes)
	}
	if w := do(h, "POST", "/api/note", `{"text":"  "}`, ck, true); w.Code != 400 {
		t.Fatalf("empty note = %d", w.Code)
	}
	w := do(h, "GET", "/api/tasks", "", ck, false)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"project":"app"`) || !strings.Contains(w.Body.String(), `"state":"queued"`) {
		t.Fatalf("tasks = %d %s", w.Code, w.Body)
	}
	if w := do(h, "GET", "/api/tasks", "", nil, false); w.Code != 401 {
		t.Fatalf("tasks without pairing = %d", w.Code)
	}
}
