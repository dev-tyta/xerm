package waka

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const key = "waka_12345678-aaaa-bbbb-cccc-123456789012"

func cfg(t *testing.T, body string) string {
	p := filepath.Join(t.TempDir(), ".wakatime.cfg")
	os.WriteFile(p, []byte(body), 0o600)
	return p
}

func TestMissingKeyDisablesPanel(t *testing.T) {
	if _, ok := ReadKey(filepath.Join(t.TempDir(), "none")); ok {
		t.Fatal("key from a missing file")
	}
	if _, ok := ReadKey(cfg(t, "[settings]\ndebug = false\n")); ok {
		t.Fatal("key from a file without api_key")
	}
	if k, ok := ReadKey(cfg(t, "[settings]\napi_key = "+key+"\n")); !ok || k != key {
		t.Fatalf("k=%q ok=%v", k, ok)
	}
}

func TestPullParsesSummaries(t *testing.T) {
	var gotAuth string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Authorization")
		io.WriteString(w, `{"data":[{"range":{"date":"2026-11-18"},"grand_total":{"total_seconds":7200},"projects":[{"name":"clipxt","total_seconds":5400},{"name":"certin","total_seconds":1800}]}]}`)
	}))
	defer srv.Close()
	c := &Client{Base: srv.URL, Key: key, Now: time.Now}
	days, err := c.Summaries(7)
	if err != nil || len(days) != 1 || days[0].Seconds != 7200 || days[0].Projects["clipxt"] != 5400 || days[0].Date != "2026-11-18" {
		t.Fatalf("days=%+v err=%v", days, err)
	}
	if gotAuth != "Basic "+base64.StdEncoding.EncodeToString([]byte(key)) {
		t.Fatalf("auth = %q", gotAuth)
	}
}

func TestPullCachesForFifteenMinutes(t *testing.T) {
	n := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { n++; io.WriteString(w, `{"data":[]}`) }))
	defer srv.Close()
	now := time.Unix(1_000_000, 0)
	c := &Client{Base: srv.URL, Key: key, Now: func() time.Time { return now }}
	c.Summaries(7)
	c.Summaries(7)
	now = now.Add(16 * time.Minute)
	c.Summaries(7)
	if n != 2 {
		t.Fatalf("requests = %d, want 2", n)
	}
}

func TestKeyNeverInLogsOrErrors(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "bad key "+r.Header.Get("Authorization"), 401)
	}))
	defer srv.Close()
	var logs bytes.Buffer
	c := &Client{Base: srv.URL, Key: key, Now: time.Now, Log: &logs}
	_, err := c.Summaries(7)
	if err == nil {
		t.Fatal("expected error")
	}
	b64 := base64.StdEncoding.EncodeToString([]byte(key))
	for _, s := range []string{err.Error(), logs.String()} {
		if strings.Contains(s, key) || strings.Contains(s, b64) {
			t.Fatalf("secret leaked: %q", s)
		}
	}
	c2 := &Client{Base: "http://127.0.0.1:1", Key: key, Now: time.Now}
	if _, err := c2.Summaries(7); err == nil || strings.Contains(err.Error(), key) {
		t.Fatalf("err = %v", err)
	}
	_ = errors.New
}

func beats() []Beat {
	t := time.Unix(1_700_000_000, 0)
	return []Beat{{Project: "/home/u/secret-project", Agent: "codex", At: t}, {Project: "/home/u/secret-project", Agent: "codex", At: t.Add(20 * time.Second)}, {Project: "/home/u/other", Agent: "aider", At: t}}
}

func TestPushDisabledByDefault(t *testing.T) {
	called := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { called = true }))
	defer srv.Close()
	c := &Client{Base: srv.URL, Key: key, Now: time.Now}
	if n, err := c.Push(false, beats()); n != 0 || err != nil || called {
		t.Fatalf("n=%d err=%v called=%v", n, err, called)
	}
}

func TestPushSkipsClaudeSessions(t *testing.T) {
	var body []byte
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { body, _ = io.ReadAll(r.Body); w.WriteHeader(201) }))
	defer srv.Close()
	c := &Client{Base: srv.URL, Key: key, Now: time.Now}
	bs := append(beats(), Beat{Project: "/home/u/claude-proj", Agent: "claude", At: time.Unix(1_700_000_000, 0)})
	if _, err := c.Push(true, bs); err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(body), "claude-proj") {
		t.Fatalf("claude session pushed (wakatime-cli already counts it): %s", body)
	}
}

func TestPushPayloadHasNoPathsAndDedupesByMinute(t *testing.T) {
	var body []byte
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { body, _ = io.ReadAll(r.Body); w.WriteHeader(201) }))
	defer srv.Close()
	c := &Client{Base: srv.URL, Key: key, Now: time.Now}
	n, err := c.Push(true, beats())
	if err != nil || n != 2 { // two codex beats in the same minute -> 1, plus aider
		t.Fatalf("n=%d err=%v", n, err)
	}
	if strings.Contains(string(body), "/home/") {
		t.Fatalf("path leaked: %s", body)
	}
	var hb []map[string]any
	json.Unmarshal(body, &hb)
	if len(hb) != 2 || hb[0]["category"] != "ai coding" || hb[0]["entity"] != "secret-project" || hb[0]["type"] != "app" {
		t.Fatalf("payload = %s", body)
	}
	if n2, _ := c.Push(true, beats()); n2 != 0 { // same minutes again: already sent
		t.Fatalf("resent %d", n2)
	}
}
