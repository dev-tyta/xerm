package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSettingsGetGathersEverythingTheWindowShows(t *testing.T) {
	t.Setenv("XERM_NOTIFY", "") // the machine\'s own setting must not leak into the test
	d, _, home := accountDaemon(t)
	t.Setenv("XERM_DATA", t.TempDir())
	os.WriteFile(filepath.Join(home, ".claude.json"), []byte(`{"oauthAccount":{"emailAddress":"me@example.com","displayName":"Me","billingType":"stripe_subscription"}}`), 0o600)
	d.NotifyPath = filepath.Join(t.TempDir(), "n.json")
	d.ReapPath = filepath.Join(t.TempDir(), "r.json")
	raw, err := call(t, d, "settings.get", nil)
	if err != nil {
		t.Fatal(err)
	}
	var s struct {
		Notify  NotifyCfg `json:"notify"`
		Reap    int       `json:"reap_minutes"`
		Style   bool      `json:"style"`
		Profile struct {
			Account string `json:"account"`
			Profile struct{ Name, Email, Plan string }
		} `json:"profile"`
	}
	if err := json.Unmarshal(raw, &s); err != nil {
		t.Fatal(err)
	}
	if !s.Notify.NeedsYou || !s.Notify.Done || s.Reap != 120 || !s.Style || s.Profile.Account != "Default" || s.Profile.Profile.Email != "me@example.com" || s.Profile.Profile.Plan != "Subscription" {
		t.Fatalf("settings = %s", raw)
	}
	if strings.Contains(string(raw), "token") {
		t.Fatalf("a token-like field in the settings reply: %s", raw)
	}
}

func TestStyleSettingPersists(t *testing.T) {
	d, _, _ := accountDaemon(t)
	t.Setenv("XERM_DATA", t.TempDir())
	if _, err := call(t, d, "style.setting", map[string]bool{"enabled": false}); err != nil {
		t.Fatal(err)
	}
	raw, _ := call(t, d, "style.setting", nil)
	if !strings.Contains(string(raw), `"enabled":false`) {
		t.Fatalf("raw = %s", raw)
	}
	raw, _ = call(t, d, "settings.get", nil)
	if !strings.Contains(string(raw), `"style":false`) {
		t.Fatalf("raw = %s", raw)
	}
}
