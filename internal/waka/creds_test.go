package waka

import (
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestCredsSavePermissionsAndPrecedence(t *testing.T) {
	dir := t.TempDir()
	p := filepath.Join(dir, "waka.json")
	cfgPath := filepath.Join(dir, ".wakatime.cfg")
	os.WriteFile(cfgPath, []byte("[settings]\napi_key = cfg-key\n"), 0o600)
	if c := LoadCreds(p, cfgPath); c.APIKey != "cfg-key" || c.Token != "" {
		t.Fatalf("creds = %+v", c)
	}
	if err := SaveCreds(p, Creds{APIKey: "file-key", Token: "tok"}); err != nil {
		t.Fatal(err)
	}
	if fi, _ := os.Stat(p); fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode().Perm())
	}
	if c := LoadCreds(p, cfgPath); c.APIKey != "file-key" || c.Token != "tok" {
		t.Fatalf("file must win: %+v", c)
	}
	os.WriteFile(p, []byte("{broken"), 0o600)
	if c := LoadCreds(p, cfgPath); c.APIKey != "cfg-key" {
		t.Fatalf("corrupt file must fall back: %+v", c)
	}
}

func TestSaveCredsRejectsJunk(t *testing.T) {
	p := filepath.Join(t.TempDir(), "w.json")
	for _, bad := range []Creds{{APIKey: "has space"}, {Token: "new\nline"}, {APIKey: strings.Repeat("x", 300)}} {
		if err := SaveCreds(p, bad); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
}

func TestLeaderboardsNeedTokenAndUseBearer(t *testing.T) {
	var auth, path string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		auth, path = r.Header.Get("Authorization"), r.URL.Path
		switch {
		case strings.HasSuffix(r.URL.Path, "/leaderboards"):
			io.WriteString(w, `{"data":[{"id":"b1","name":"My group"}]}`)
		default:
			io.WriteString(w, `{"data":[{"rank":1,"running_total":{"total_seconds":72000,"daily_average":14400},"user":{"display_name":"Ada"}},{"rank":2,"running_total":{"total_seconds":36000,"daily_average":7200},"user":{"username":"bob"}}]}`)
		}
	}))
	defer srv.Close()
	c := &Client{Base: srv.URL, Key: "k", Now: time.Now}
	if _, err := c.Leaderboards(); err != ErrNeedsToken {
		t.Fatalf("err = %v, want ErrNeedsToken", err)
	}
	c.Token = "oauth-tok-123"
	bs, err := c.Leaderboards()
	if err != nil || len(bs) != 1 || bs[0].ID != "b1" || bs[0].Name != "My group" || auth != "Bearer oauth-tok-123" {
		t.Fatalf("bs=%+v err=%v auth=%q", bs, err, auth)
	}
	rows, err := c.Leaderboard("b1")
	if err != nil || len(rows) != 2 || rows[0].Name != "Ada" || rows[0].Seconds != 72000 || rows[1].Name != "bob" || rows[0].Rank != 1 || !strings.HasSuffix(path, "/leaderboards/b1") {
		t.Fatalf("rows=%+v err=%v path=%s", rows, err, path)
	}
}

func TestLeaderboardIDIsValidated(t *testing.T) {
	c := &Client{Base: "http://127.0.0.1:1", Token: "t", Now: time.Now}
	if _, err := c.Leaderboard("../../users/current"); err == nil || !strings.Contains(err.Error(), "invalid") {
		t.Fatalf("err = %v", err)
	}
}

func TestTokenNeverLeaks(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "echo "+r.Header.Get("Authorization"), 401)
	}))
	defer srv.Close()
	c := &Client{Base: srv.URL, Token: "SECRET-TOKEN-xyz", Now: time.Now}
	if _, err := c.Leaderboards(); err == nil || strings.Contains(err.Error(), "SECRET-TOKEN-xyz") {
		t.Fatalf("err = %v", err)
	}
}

func TestErrorShowsWakaTimesReasonWithoutSecrets(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(403)
		io.WriteString(w, `{"error":"This resource requires scopes: read_private_leaderboards. SECRET-TOKEN-xyz"}`)
	}))
	defer srv.Close()
	c := &Client{Base: srv.URL, Token: "SECRET-TOKEN-xyz", Now: time.Now}
	_, err := c.Leaderboards()
	if err == nil || !strings.Contains(err.Error(), "read_private_leaderboards") || strings.Contains(err.Error(), "SECRET-TOKEN-xyz") {
		t.Fatalf("err = %v", err)
	}
}
