package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/accounts"
	"xerm/internal/store"
	"xerm/internal/tasks"
)

func accountDaemon(t *testing.T) (*Daemon, *fakeStarter, string) {
	t.Helper()
	d, fs := taskDaemon(t, tasks.Policy{})
	home := t.TempDir()
	d.Accounts = &accounts.Store{Path: filepath.Join(home, "xerm", "accounts.json"), Home: home}
	d.Store = store.New(filepath.Join(home, ".claude", "projects"), t.TempDir())
	return d, fs, home
}

func TestAccountsListAddAndLoginTerminal(t *testing.T) {
	d, fs, home := accountDaemon(t)
	res, err := call(t, d, "accounts.add", map[string]string{"name": "Work"})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(res), `"id":"work"`) {
		t.Fatalf("add = %s", res)
	}
	raw, _ := call(t, d, "accounts.list", nil)
	var list []struct {
		ID       string `json:"id"`
		SignedIn bool   `json:"signed_in"`
		Reason   string `json:"reason"`
	}
	json.Unmarshal(raw, &list)
	if len(list) != 2 || list[1].ID != "work" || list[1].SignedIn || list[1].Reason != "not signed in" {
		t.Fatalf("list = %s", raw)
	}
	if _, err := call(t, d, "accounts.login", map[string]string{"id": "work"}); err != nil {
		t.Fatal(err)
	}
	got := fs.launched[0]
	if got.ConfigDir != filepath.Join(home, ".claude-work") || got.Account != "Work" || got.Prompt != "" {
		t.Fatalf("login launch = %+v", got)
	}
}

func TestNewAgentRunsUnderTheChosenAccount(t *testing.T) {
	d, fs, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	proj := t.TempDir()
	if _, err := call(t, d, "agent.start", map[string]string{"project": proj, "account": "work"}); err != nil {
		t.Fatal(err)
	}
	if g := fs.launched[0]; g.ConfigDir != filepath.Join(home, ".claude-work") || g.Account != "Work" {
		t.Fatalf("launched = %+v", g)
	}
	if _, err := call(t, d, "agent.start", map[string]string{"project": proj, "account": "nope"}); err == nil {
		t.Fatal("unknown account accepted")
	}
	call(t, d, "agent.start", map[string]string{"project": proj})
	if g := fs.launched[1]; g.ConfigDir != "" {
		t.Fatalf("default account must not set CLAUDE_CONFIG_DIR: %+v", g)
	}
}

func seedSession(t *testing.T, root, account, sid string) string {
	t.Helper()
	dir := filepath.Join(root, "-home-u-p")
	os.MkdirAll(dir, 0o755)
	p := filepath.Join(dir, sid+".jsonl")
	ts := time.Now().Add(-time.Minute).UTC().Format(time.RFC3339)
	os.WriteFile(p, []byte(`{"type":"user","timestamp":"`+ts+`","cwd":"/home/u/p","message":{"role":"user","content":"hi"}}`+"\n"), 0o600)
	return p
}

func TestResumeSticksToTheSessionsOwnAccount(t *testing.T) { // sticky: no silent switching
	d, fs, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	d.refreshAccountRoots()
	seedSession(t, filepath.Join(home, ".claude-work", "projects"), "Work", "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")
	proj := t.TempDir()
	if _, err := call(t, d, "agent.start", map[string]string{"project": proj, "resume": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}); err != nil {
		t.Fatal(err)
	}
	if g := fs.launched[0]; g.Account != "Work" || g.ConfigDir != filepath.Join(home, ".claude-work") {
		t.Fatalf("resume left its account: %+v", g)
	}
}

func TestContinueUnderAnotherAccountCopiesTheTranscriptOnly(t *testing.T) {
	d, fs, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	d.refreshAccountRoots()
	sid := "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
	src := seedSession(t, filepath.Join(home, ".claude", "projects"), "Default", sid)
	if _, err := call(t, d, "agent.start", map[string]string{"project": t.TempDir(), "resume": sid, "account": "work"}); err != nil {
		t.Fatal(err)
	}
	dst := filepath.Join(home, ".claude-work", "projects", "-home-u-p", sid+".jsonl")
	if _, err := os.Stat(dst); err != nil {
		t.Fatalf("transcript not copied: %v", err)
	}
	if _, err := os.Stat(src); err != nil {
		t.Fatal("original removed")
	}
	if g := fs.launched[0]; g.Account != "Work" {
		t.Fatalf("launched = %+v", g)
	}
}
