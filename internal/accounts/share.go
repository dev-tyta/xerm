package accounts

import (
	"os"
	"path/filepath"
)

// SharedNames are what every account shares with the default one: the things that make a login "set up" (skills, plugins, agents,
// commands, instructions, settings) and the history that should be one list. Logins and each account's own sessions stay separate.
var SharedNames = []string{"skills", "plugins", "agents", "commands", "CLAUDE.md", "settings.json", "history.jsonl", "projects", "file-history"}

// SyncShared makes each extra account's copy of SharedNames a link to the default account's, so a skill installed or a setting
// changed in one login shows in all of them. A real file or folder already there is kept, renamed to NAME.presync-bak, never deleted.
// It returns what it changed.
func (s *Store) SyncShared() []string {
	def := s.def().Dir
	var changed []string
	for _, a := range s.List() {
		if a.ID == "default" || a.Dir == def {
			continue
		}
		for _, n := range SharedNames {
			src, dst := filepath.Join(def, n), filepath.Join(a.Dir, n)
			if _, err := os.Lstat(src); err != nil {
				continue // nothing to share yet
			}
			if cur, err := os.Readlink(dst); err == nil && cur == src {
				continue
			}
			if _, err := os.Lstat(dst); err == nil {
				bak := dst + ".presync-bak"
				if _, err := os.Lstat(bak); err == nil {
					continue // an earlier backup exists: do not guess which to keep
				}
				if os.Rename(dst, bak) != nil {
					continue
				}
			}
			if os.Symlink(src, dst) == nil {
				changed = append(changed, dst)
			}
		}
	}
	return changed
}
