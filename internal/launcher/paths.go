package launcher

import (
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
)

// userBinDirs are the places a user's tools usually live that a systemd service's bare PATH misses.
func userBinDirs() []string {
	home, _ := os.UserHomeDir()
	dirs := []string{filepath.Join(home, ".local", "bin"), filepath.Join(home, ".npm-global", "bin"), filepath.Join(home, ".bun", "bin")}
	nvm, _ := filepath.Glob(filepath.Join(home, ".nvm", "versions", "node", "*", "bin"))
	sort.Sort(sort.Reverse(sort.StringSlice(nvm))) // newest node first
	dirs = append(dirs, nvm...)
	return append(dirs, "/usr/local/bin", "/usr/bin", "/bin", "/snap/bin")
}

func executable(p string) bool {
	fi, err := os.Stat(p)
	return err == nil && !fi.IsDir() && fi.Mode()&0o111 != 0
}

// FindBinary returns the absolute path of name: first on PATH, then in the usual per-user locations.
// It returns "" when the program is not installed.
func FindBinary(name string) string {
	if p, err := exec.LookPath(name); err == nil {
		if abs, err := filepath.Abs(p); err == nil {
			return abs
		}
		return p
	}
	for _, d := range userBinDirs() {
		if p := filepath.Join(d, name); executable(p) {
			return p
		}
	}
	return ""
}

// PanePath is the PATH given to a session xerm starts: the user's tool directories, then the daemon's own.
func PanePath() string {
	seen := map[string]bool{}
	var out []string
	add := func(d string) {
		if d != "" && !seen[d] {
			seen[d] = true
			out = append(out, d)
		}
	}
	for _, d := range userBinDirs() {
		if fi, err := os.Stat(d); err == nil && fi.IsDir() {
			add(d)
		}
	}
	for _, d := range strings.Split(os.Getenv("PATH"), ":") {
		add(d)
	}
	return strings.Join(out, ":")
}
