package accounts

import (
	"os"
	"path/filepath"
	"testing"
)

func TestSyncSharedLinksSkillsAndKeepsABackup(t *testing.T) {
	home := t.TempDir()
	s := &Store{Home: home, Path: filepath.Join(home, "accounts.json")}
	def := filepath.Join(home, ".claude")
	os.MkdirAll(filepath.Join(def, "skills", "impeccable"), 0o755)
	os.WriteFile(filepath.Join(def, "CLAUDE.md"), []byte("rules"), 0o644)
	a, err := s.add("Personal") // (the unsynced step, so the account has its own skills to be backed up)
	if err != nil {
		t.Fatal(err)
	}
	os.MkdirAll(filepath.Join(a.Dir, "skills", "old"), 0o755) // its own, different skills
	os.WriteFile(filepath.Join(a.Dir, ".credentials.json"), []byte("secret"), 0o600)
	if n := len(s.SyncShared()); n != 2 {
		t.Fatalf("changed %d, want skills and CLAUDE.md", n)
	}
	if _, err := os.Stat(filepath.Join(a.Dir, "skills", "impeccable")); err != nil {
		t.Fatal("the skill is not visible through the account")
	}
	if _, err := os.Stat(filepath.Join(a.Dir, "skills.presync-bak", "old")); err != nil {
		t.Fatal("the account's own skills folder was not kept as a backup")
	}
	if b, _ := os.ReadFile(filepath.Join(a.Dir, ".credentials.json")); string(b) != "secret" {
		t.Fatal("login touched")
	}
	if n := len(s.SyncShared()); n != 0 {
		t.Fatalf("second run changed %d", n)
	}
}
