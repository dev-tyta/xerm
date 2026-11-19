package daemon

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

func wakaDaemon(t *testing.T, base string) *Daemon {
	d := hoursDaemon(t)
	d.WakaCredsPath = filepath.Join(t.TempDir(), "waka.json")
	d.WakaCfgPath = filepath.Join(t.TempDir(), "none.cfg")
	d.WakaBase = base
	d.ReloadWaka()
	return d
}

func TestWakaSetStatusNeverReturnsSecrets(t *testing.T) {
	d := wakaDaemon(t, "")
	res, _ := d.Handle("waka.status", nil)
	b, _ := json.Marshal(res)
	if !strings.Contains(string(b), `"has_key":false`) || !strings.Contains(string(b), `"has_token":false`) {
		t.Fatalf("status = %s", b)
	}
	if _, err := d.Handle("waka.set", json.RawMessage(`{"api_key":"waka_abc-123","token":"tok.en_456"}`)); err != nil {
		t.Fatal(err)
	}
	res, _ = d.Handle("waka.status", nil)
	b, _ = json.Marshal(res)
	if !strings.Contains(string(b), `"has_key":true`) || !strings.Contains(string(b), `"has_token":true`) {
		t.Fatalf("status = %s", b)
	}
	if strings.Contains(string(b), "abc-123") || strings.Contains(string(b), "tok.en_456") {
		t.Fatalf("secret leaked over IPC: %s", b)
	}
	if _, err := d.Handle("waka.set", json.RawMessage(`{"api_key":"bad key"}`)); err == nil {
		t.Fatal("accepted a junk key")
	}
}

func TestLeaderboardOpNeedsTokenThenReturnsRows(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasSuffix(r.URL.Path, "/leaderboards") {
			io.WriteString(w, `{"data":[{"id":"b1","name":"My group"}]}`)
			return
		}
		io.WriteString(w, `{"data":[{"rank":1,"running_total":{"total_seconds":3600,"daily_average":600},"user":{"display_name":"Ada"}}]}`)
	}))
	defer srv.Close()
	d := wakaDaemon(t, srv.URL)
	res, err := d.Handle("hours.leaderboard", nil)
	if err != nil {
		t.Fatal(err)
	}
	if b, _ := json.Marshal(res); !strings.Contains(string(b), `"needs_token":true`) {
		t.Fatalf("res = %s", b)
	}
	d.Handle("waka.set", json.RawMessage(`{"token":"tok123"}`))
	res, err = d.Handle("hours.leaderboard", nil)
	b, _ := json.Marshal(res)
	if err != nil || !strings.Contains(string(b), `"My group"`) || !strings.Contains(string(b), `"Ada"`) {
		t.Fatalf("res=%s err=%v", b, err)
	}
}
