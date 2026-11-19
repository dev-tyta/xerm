package daemon

import (
	"encoding/json"
	"fmt"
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

func TestUsageIsSplitPerAccount(t *testing.T) {
	d, _, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	live := t.TempDir()
	d.LiveDir = live
	now := time.Now().Unix()
	os.WriteFile(filepath.Join(live, "a.json"), []byte(fmt.Sprintf(`{"session_id":"a","five_hour_pct":20,"five_hour_resets":%d,"seven_day_pct":50,"updated_at":%d}`, now+3600, now-30)), 0o600)
	os.WriteFile(filepath.Join(live, "b.json"), []byte(fmt.Sprintf(`{"session_id":"b","five_hour_pct":85,"five_hour_resets":%d,"seven_day_pct":10,"updated_at":%d,"config_dir":%q}`, now+1800, now-5, filepath.Join(home, ".claude-work"))), 0o600)
	d.Tick(time.Now(), false)
	rep, _ := d.Snapshot()
	if rep.AccountUsage["Default"] == nil || rep.AccountUsage["Work"] == nil {
		t.Fatalf("account usage = %+v", rep.AccountUsage)
	}
	if d, w := rep.AccountUsage["Default"], rep.AccountUsage["Work"]; d.FiveHourPct != 20 || w.FiveHourPct != 85 || w.SevenDayPct != 10 || w.Account != "Work" {
		t.Fatalf("default=%+v work=%+v", d, w)
	}
	if rep.Usage == nil || rep.Usage.Account != "Work" || rep.Usage.FiveHourPct != 85 {
		t.Fatalf("headline usage must be the most recently updated account: %+v", rep.Usage)
	}
}

func TestRenameAndRemoveOps(t *testing.T) {
	d, _, _ := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	if _, err := call(t, d, "accounts.rename", map[string]string{"id": "work", "name": "Client A"}); err != nil {
		t.Fatal(err)
	}
	raw, _ := call(t, d, "accounts.list", nil)
	if !strings.Contains(string(raw), `"Client A"`) {
		t.Fatalf("list = %s", raw)
	}
	if _, err := call(t, d, "accounts.remove", map[string]string{"id": "default"}); err == nil {
		t.Fatal("removed default")
	}
	if _, err := call(t, d, "accounts.remove", map[string]string{"id": "work"}); err != nil {
		t.Fatal(err)
	}
}

func TestAddingAnAccountInstallsTheUsageTapThere(t *testing.T) {
	d, _, home := accountDaemon(t)
	var got string
	d.TapInstaller = func(dir string) error { got = dir; return nil }
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	if got != filepath.Join(home, ".claude-work") {
		t.Fatalf("tap installed into %q", got)
	}
}

func TestSwitchingTheActiveAccountOnlyAffectsNewSessions(t *testing.T) {
	d, fs, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	if _, err := call(t, d, "accounts.activate", map[string]string{"id": "work"}); err == nil {
		t.Fatal("activated an account that is not signed in")
	}
	os.WriteFile(filepath.Join(home, ".claude-work", ".credentials.json"), []byte(`{"claudeAiOauth":{"accessToken":"a","refreshToken":"b"}}`), 0o600)
	if _, err := call(t, d, "accounts.activate", map[string]string{"id": "work"}); err != nil {
		t.Fatal(err)
	}
	call(t, d, "agent.start", map[string]string{"project": t.TempDir()})
	if g := fs.launched[0]; g.Account != "Work" || g.ConfigDir != filepath.Join(home, ".claude-work") {
		t.Fatalf("new session ignored the active account: %+v", g)
	}
	raw, _ := call(t, d, "accounts.list", nil)
	if !strings.Contains(string(raw), `"active":true`) {
		t.Fatalf("list = %s", raw)
	}
	// resuming a session keeps ITS account no matter which one is active (sticky)
	call(t, d, "accounts.activate", map[string]string{"id": "default"})
	d.refreshAccountRoots()
	sid := "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
	seedSession(t, filepath.Join(home, ".claude-work", "projects"), "Work", sid)
	call(t, d, "agent.start", map[string]string{"project": t.TempDir(), "resume": sid})
	if g := fs.launched[1]; g.Account != "Work" {
		t.Fatalf("resume left its own account: %+v", g)
	}
}

func TestViewsCarryLiveCostAndContext(t *testing.T) {
	d, _, _ := accountDaemon(t)
	live := t.TempDir()
	d.LiveDir = live
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"sess1","cwd":"/p/demo","status":"working","updated":`+fmt.Sprint(time.Now().Unix())+`}`), 0o644)
	d.Store = store.New(t.TempDir(), drop)
	os.WriteFile(filepath.Join(live, "sess1.json"), []byte(`{"session_id":"sess1","context_pct":41.5,"cost_usd":3.25,"updated_at":`+fmt.Sprint(time.Now().Unix())+`}`), 0o600)
	d.Tick(time.Now(), false)
	rep, _ := d.Snapshot()
	if len(rep.Sessions) != 1 || rep.Sessions[0].CostUSD != 3.25 || rep.Sessions[0].ContextPct != 41.5 {
		t.Fatalf("session = %+v", rep.Sessions)
	}
}

func TestQueuedTasksStartUnderTheActiveAccount(t *testing.T) { // review I12
	d, fs, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	os.WriteFile(filepath.Join(home, ".claude-work", ".credentials.json"), []byte(`{"claudeAiOauth":{"accessToken":"a","refreshToken":"b"}}`), 0o600)
	call(t, d, "accounts.activate", map[string]string{"id": "work"})
	tk := addQueued(t, d, "job")
	if _, err := call(t, d, "task.approve", map[string]string{"id": tk.ID}); err != nil {
		t.Fatal(err)
	}
	if g := fs.launched[0]; g.Account != "Work" || g.ConfigDir != filepath.Join(home, ".claude-work") {
		t.Fatalf("task ignored the active account: %+v", g)
	}
}

func TestClientCannotChooseAnArbitraryConfigDirForATask(t *testing.T) { // review I12
	d, fs, _ := accountDaemon(t)
	raw, err := call(t, d, "task.add", map[string]any{"title": "x", "prompt": "p", "project": t.TempDir(), "config_dir": "/tmp/attacker", "account": "Evil"})
	if err != nil {
		t.Fatal(err)
	}
	var tk tasks.Task
	json.Unmarshal(raw, &tk)
	if tk.ConfigDir != "" || tk.Account != "" {
		t.Fatalf("client-supplied account fields were stored: %+v", tk)
	}
	call(t, d, "task.queue", map[string]string{"id": tk.ID})
	call(t, d, "task.approve", map[string]string{"id": tk.ID})
	if g := fs.launched[0]; g.ConfigDir == "/tmp/attacker" {
		t.Fatalf("launched with a client-chosen folder: %+v", g)
	}
}

func TestDefaultAccountCanAlwaysBeActivated(t *testing.T) { // review I10
	d, _, _ := accountDaemon(t) // no .credentials.json anywhere: API-key users have none
	if _, err := call(t, d, "accounts.activate", map[string]string{"id": "default"}); err != nil {
		t.Fatalf("default must always be selectable: %v", err)
	}
}

func TestResumeIDIsValidatedBeforeAnyCopyHappens(t *testing.T) { // review minor
	d, _, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	d.refreshAccountRoots()
	if _, err := call(t, d, "agent.start", map[string]string{"project": t.TempDir(), "resume": "../../../x", "account": "work"}); err == nil {
		t.Fatal("accepted a traversing resume id")
	}
	if m, _ := filepath.Glob(filepath.Join(home, ".claude-work", "projects", "*", "*")); len(m) != 0 {
		t.Fatalf("a file was copied before validation: %v", m)
	}
}

func TestNewestCopyOfASessionWinsAndItAppearsOnce(t *testing.T) { // review I9
	d, _, home := accountDaemon(t)
	call(t, d, "accounts.add", map[string]string{"name": "Work"})
	d.refreshAccountRoots()
	sid := "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
	a := seedSession(t, filepath.Join(home, ".claude", "projects"), "Default", sid)
	b := seedSession(t, filepath.Join(home, ".claude-work", "projects"), "Work", sid)
	past := time.Now().Add(-time.Hour)
	os.Chtimes(a, past, past) // Default's copy is the stale one
	d.Tick(time.Now(), false)
	rep, _ := d.Snapshot()
	n := 0
	for _, v := range rep.Sessions {
		if v.SID == sid {
			n++
			if v.Account != "Work" {
				t.Fatalf("the newest copy lives in Work, view says %q", v.Account)
			}
		}
	}
	if n != 1 {
		t.Fatalf("the session appears %d times", n)
	}
	if _, acct, _ := d.Store.TranscriptPath(sid); acct != "Work" {
		t.Fatalf("TranscriptPath returned the stale copy (%s)", acct)
	}
	_ = b
}

func TestUsageFromAnUnknownAccountFolderIsNotCountedAsDefault(t *testing.T) { // review minor
	d, _, home := accountDaemon(t)
	d.LiveDir = t.TempDir()
	now := time.Now().Unix()
	os.WriteFile(filepath.Join(d.LiveDir, "a.json"), []byte(fmt.Sprintf(`{"session_id":"a","five_hour_pct":99,"updated_at":%d,"config_dir":%q}`, now, filepath.Join(home, ".claude-removed"))), 0o600)
	d.Tick(time.Now(), false)
	rep, _ := d.Snapshot()
	if u := rep.AccountUsage["Default"]; u != nil && u.FiveHourPct == 99 {
		t.Fatal("a removed account's usage leaked into Default")
	}
}
