package accounts

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func newStore(t *testing.T) (*Store, string) {
	t.Helper()
	home := t.TempDir()
	return &Store{Path: filepath.Join(home, "xerm", "accounts.json"), Home: home}, home
}

func TestDefaultAccountAlwaysListed(t *testing.T) {
	s, home := newStore(t)
	list := s.List()
	if len(list) != 1 || list[0].ID != "default" || list[0].Dir != filepath.Join(home, ".claude") {
		t.Fatalf("list = %+v", list)
	}
}

func TestAddCreatesIsolatedConfigDirAndPersists(t *testing.T) {
	s, home := newStore(t)
	a, err := s.Add("Work Account!")
	if err != nil {
		t.Fatal(err)
	}
	if a.ID != "work-account" || a.Dir != filepath.Join(home, ".claude-work-account") {
		t.Fatalf("a = %+v", a)
	}
	if fi, err := os.Stat(a.Dir); err != nil || !fi.IsDir() || fi.Mode().Perm() != 0o700 {
		t.Fatalf("dir not private: %v %v", fi, err)
	}
	s2 := &Store{Path: s.Path, Home: home}
	if got := s2.List(); len(got) != 2 || got[1].Name != "Work Account!" {
		t.Fatalf("reloaded = %+v", got)
	}
	if _, err := s.Add("work account"); err == nil {
		t.Fatal("duplicate id accepted")
	}
}

func TestAddRejectsBadNames(t *testing.T) {
	s, _ := newStore(t)
	for _, bad := range []string{"", "  ", "../etc", strings.Repeat("x", 80), "default"} {
		if _, err := s.Add(bad); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestCorruptFileFallsBackToDefault(t *testing.T) {
	s, _ := newStore(t)
	os.MkdirAll(filepath.Dir(s.Path), 0o700)
	os.WriteFile(s.Path, []byte("{broken"), 0o600)
	if got := s.List(); len(got) != 1 {
		t.Fatalf("list = %+v", got)
	}
}

func TestByIDAndDirTraversalIsRefused(t *testing.T) {
	s, _ := newStore(t)
	s.Add("alt")
	if a, ok := s.ByID("alt"); !ok || a.Name != "alt" {
		t.Fatal("alt not found")
	}
	if _, ok := s.ByID("../x"); ok {
		t.Fatal("found a junk id")
	}
}

func TestStatusNotSignedInWhenNoCredentials(t *testing.T) {
	s, _ := newStore(t)
	a, _ := s.Add("alt")
	st := Check(a, time.Now())
	if st.SignedIn || st.Reason != "not signed in" {
		t.Fatalf("st = %+v", st)
	}
}

func TestStatusSignedInWithCredentialsAndNeverExposesTokens(t *testing.T) {
	s, _ := newStore(t)
	a, _ := s.Add("alt")
	os.WriteFile(filepath.Join(a.Dir, ".credentials.json"), []byte(`{"claudeAiOauth":{"accessToken":"SECRET-AT","refreshToken":"SECRET-RT","expiresAt":9999999999999}}`), 0o600)
	st := Check(a, time.Now())
	if !st.SignedIn || st.Reason != "" {
		t.Fatalf("st = %+v", st)
	}
	if strings.Contains(strings.ToLower(st.Reason+st.Detail), "secret") {
		t.Fatal("token leaked into status")
	}
}

func TestStatusNeedsLoginWhenRecentTranscriptShowsAuthError(t *testing.T) {
	s, _ := newStore(t)
	a, _ := s.Add("alt")
	os.WriteFile(filepath.Join(a.Dir, ".credentials.json"), []byte(`{"claudeAiOauth":{"accessToken":"x","refreshToken":"y","expiresAt":1}}`), 0o600)
	proj := filepath.Join(a.Dir, "projects", "-p")
	os.MkdirAll(proj, 0o755)
	os.WriteFile(filepath.Join(proj, "s.jsonl"), []byte(`{"type":"assistant","isApiErrorMessage":true,"timestamp":"2026-11-19T07:00:00Z","message":{"content":[{"type":"text","text":"Invalid API key · Please run /login"}]}}`+"\n"), 0o600)
	st := Check(a, time.Date(2026, 11, 19, 8, 0, 0, 0, time.UTC))
	if st.SignedIn || st.Reason != "sign in again" {
		t.Fatalf("st = %+v", st)
	}
	old := Check(a, time.Date(2026, 11, 25, 8, 0, 0, 0, time.UTC)) // a week later: stale signal, ignore
	if !old.SignedIn {
		t.Fatalf("stale auth error must not flag the account: %+v", old)
	}
}

func TestCopyTranscriptKeepsFolderNeverOverwrites(t *testing.T) {
	src := filepath.Join(t.TempDir(), "projects", "-home-u-p", "sid1.jsonl")
	os.MkdirAll(filepath.Dir(src), 0o755)
	os.WriteFile(src, []byte("ORIGINAL\n"), 0o600)
	dst := t.TempDir()
	if err := CopyTranscript(src, dst); err != nil {
		t.Fatal(err)
	}
	got := filepath.Join(dst, "projects", "-home-u-p", "sid1.jsonl")
	if b, _ := os.ReadFile(got); string(b) != "ORIGINAL\n" {
		t.Fatalf("copy = %q", b)
	}
	if fi, _ := os.Stat(got); fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode().Perm())
	}
	os.WriteFile(got, []byte("EDITED-IN-OTHER-ACCOUNT\n"), 0o600)
	CopyTranscript(src, dst)
	if b, _ := os.ReadFile(got); string(b) != "EDITED-IN-OTHER-ACCOUNT\n" {
		t.Fatal("overwrote the other account's copy")
	}
	if b, _ := os.ReadFile(src); string(b) != "ORIGINAL\n" {
		t.Fatal("source changed")
	}
}

func TestRenameAndRemove(t *testing.T) {
	s, home := newStore(t)
	s.Add("Work")
	if err := s.Rename("work", "Day job"); err != nil {
		t.Fatal(err)
	}
	if a, _ := s.ByID("work"); a.Name != "Day job" || a.Dir != filepath.Join(home, ".claude-work") {
		t.Fatalf("a = %+v (folder must not move)", a)
	}
	if err := s.Rename("default", "Personal"); err != nil {
		t.Fatal(err)
	}
	if got := s.List(); got[0].Name != "Personal" || got[1].Name != "Day job" {
		t.Fatalf("list = %+v", got)
	}
	if err := s.Rename("work", "personal"); err == nil {
		t.Fatal("duplicate name (case-insensitive) accepted")
	}
	if err := s.Rename("work", ""); err == nil {
		t.Fatal("empty name accepted")
	}
	if err := s.Remove("default"); err == nil {
		t.Fatal("removed the default account")
	}
	if err := s.Remove("work"); err != nil {
		t.Fatal(err)
	}
	if len(s.List()) != 1 {
		t.Fatalf("list = %+v", s.List())
	}
	if _, err := os.Stat(filepath.Join(home, ".claude-work")); err != nil {
		t.Fatal("removing an account must not delete its folder")
	}
	if s.List()[0].Name != "Personal" {
		t.Fatal("default name lost after remove")
	}
}

func TestActiveAccountDefaultsPersistsAndFallsBack(t *testing.T) {
	s, _ := newStore(t)
	if s.Active() != "default" {
		t.Fatal("active must default to the default account")
	}
	s.Add("Work")
	if err := s.SetActive("work"); err != nil {
		t.Fatal(err)
	}
	if (&Store{Path: s.Path, Home: s.Home}).Active() != "work" {
		t.Fatal("active not persisted")
	}
	if err := s.SetActive("ghost"); err == nil {
		t.Fatal("unknown account accepted")
	}
	s.Rename("work", "Day job") // saving other fields must keep the choice
	if s.Active() != "work" {
		t.Fatal("rename lost the active account")
	}
	s.Remove("work")
	if s.Active() != "default" {
		t.Fatal("removed account is still active")
	}
}

func TestAddRejectsANameAnyAccountAlreadyUsesCaseInsensitively(t *testing.T) { // review I8
	s, _ := newStore(t)
	if err := s.Rename("default", "Personal"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Add("personal"); err == nil {
		t.Fatal("added an account named like the renamed default one")
	}
	if _, err := s.Add("Work"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Add("WORK"); err == nil {
		t.Fatal("duplicate name accepted")
	}
}

func TestNormalAssistantTextAboutLoginDoesNotFlagTheAccount(t *testing.T) { // review I10
	s, _ := newStore(t)
	a, _ := s.Add("alt")
	os.WriteFile(filepath.Join(a.Dir, ".credentials.json"), []byte(`{"claudeAiOauth":{"accessToken":"x","refreshToken":"y"}}`), 0o600)
	proj := filepath.Join(a.Dir, "projects", "-p")
	os.MkdirAll(proj, 0o755)
	os.WriteFile(filepath.Join(proj, "s.jsonl"), []byte(`{"type":"assistant","timestamp":"2026-11-19T07:00:00Z","message":{"content":[{"type":"text","text":"The error says Please run /login and authentication_error appears in accounts.go"}]}}`+"\n"), 0o600)
	if st := Check(a, time.Date(2026, 11, 19, 8, 0, 0, 0, time.UTC)); !st.SignedIn {
		t.Fatalf("ordinary talk about login flagged the account: %+v", st)
	}
}

func TestCopyTranscriptRefreshesAnOlderCopyKeepingABackup(t *testing.T) { // review I9
	src := filepath.Join(t.TempDir(), "projects", "-p", "sid1.jsonl")
	os.MkdirAll(filepath.Dir(src), 0o755)
	os.WriteFile(src, []byte("NEWER\n"), 0o600)
	dst := t.TempDir()
	got := filepath.Join(dst, "projects", "-p", "sid1.jsonl")
	os.MkdirAll(filepath.Dir(got), 0o755)
	os.WriteFile(got, []byte("OLDER\n"), 0o600)
	past := time.Now().Add(-time.Hour)
	os.Chtimes(got, past, past)
	if err := CopyTranscript(src, dst); err != nil {
		t.Fatal(err)
	}
	if b, _ := os.ReadFile(got); string(b) != "NEWER\n" {
		t.Fatalf("the older copy was not refreshed: %q", b)
	}
	if m, _ := filepath.Glob(got + ".bak-xerm-*"); len(m) != 1 {
		t.Fatalf("no backup of the replaced copy: %v", m)
	}
	// the destination is newer than the source: leave it alone (it has later turns)
	os.WriteFile(got, []byte("LATER-IN-OTHER-ACCOUNT\n"), 0o600)
	old := time.Now().Add(-2 * time.Hour)
	os.Chtimes(src, old, old)
	CopyTranscript(src, dst)
	if b, _ := os.ReadFile(got); string(b) != "LATER-IN-OTHER-ACCOUNT\n" {
		t.Fatal("overwrote a newer copy")
	}
}
