package main

import (
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
	"time"

	"xerm/internal/accounts"
	"xerm/internal/style"
)

func init() { commands["claude"] = claudeCmd }

type plan struct {
	Mode    string   // "direct" | "tmux"
	Env     []string // environment to set for claude
	Unset   []string // variables that must not be inherited (the default account clears CLAUDE_CONFIG_DIR)
	Session string   // tmux session name (tmux mode)
	Args    []string
}

var nonInteractive = map[string]bool{"-p": true, "--print": true, "--version": true, "-v": true, "--help": true, "-h": true,
	"mcp": true, "config": true, "doctor": true, "update": true, "install": true, "setup-token": true, "plugin": true, "migrate-installer": true}

var unsafeName = regexp.MustCompile(`[^A-Za-z0-9_-]+`)

// planClaude decides how to start claude: always under the account chosen in xerm, and (for an interactive
// terminal) inside a tmux session so xerm can link to it, embed its terminal and read its prompts.
func planClaude(args []string, cwd string, getenv func(string) string, acct accounts.Account, isTTY, haveTmux bool, now time.Time) plan {
	p := plan{Mode: "direct", Args: style.Apply(args)}
	p.Env = append(p.Env, "XERM_ACCOUNT="+acct.Name)
	if acct.ID != "" && acct.ID != "default" {
		p.Env = append(p.Env, "CLAUDE_CONFIG_DIR="+acct.Dir)
	} else {
		p.Unset = append(p.Unset, "CLAUDE_CONFIG_DIR") // an inherited value must not override the chosen account
	}
	if getenv("TMUX") != "" || getenv("XERM_NO_TMUX") != "" || !isTTY || !haveTmux {
		return p
	}
	for _, a := range args {
		if nonInteractive[a] {
			return p
		}
	}
	p.Mode = "tmux"
	p.Session = "sub-claude-" + unsafeName.ReplaceAllString(filepath.Base(cwd), "_") + "-" + now.Format("150405")
	return p
}

func claudeCmd(args []string, out, errw io.Writer) int {
	home, _ := os.UserHomeDir()
	st := &accounts.Store{Path: filepath.Join(dataDir(), "accounts.json"), Home: home}
	acct, _ := st.ByID(st.Active())
	real, err := exec.LookPath("claude")
	if err != nil {
		fmt.Fprintln(errw, "xerm: claude is not installed or not on PATH")
		return 127
	}
	cwd, _ := os.Getwd()
	tmuxPath, tmuxErr := exec.LookPath("tmux")
	p := planClaude(args, cwd, os.Getenv, acct, isChar(os.Stdin) && isChar(os.Stdout), tmuxErr == nil, time.Now())
	env := mergeEnv(os.Environ(), p.Env, p.Unset)
	if p.Mode == "direct" {
		return execOrFail(real, append([]string{"claude"}, p.Args...), env, errw)
	}
	p.Session = uniqueSession(p.Session, func(n string) bool {
		return exec.Command(tmuxPath, "has-session", "-t", "="+n).Run() == nil
	})
	self, _ := os.Executable()
	envFile, werr := writeEnvFile(envDir(), sessionEnv(p, os.Environ()))
	if werr != nil {
		fmt.Fprintf(errw, "xerm: could not prepare the session (%v); starting claude directly\n", werr)
		return execOrFail(real, append([]string{"claude"}, p.Args...), env, errw)
	}
	a := tmuxArgs(p, cwd, self, real, envFile)
	if o, err := exec.Command(tmuxPath, a...).CombinedOutput(); err != nil {
		_ = os.Remove(envFile)
		fmt.Fprintf(errw, "xerm: could not start tmux (%v: %s); starting claude directly\n", err, strings.TrimSpace(string(o)))
		return execOrFail(real, append([]string{"claude"}, p.Args...), env, errw)
	}
	for _, o := range [][]string{{"status", "off"}, {"mouse", "on"}, {"history-limit", "20000"}, {"window-size", "latest"}} {
		_ = exec.Command(tmuxPath, append([]string{"set-option", "-t", "=" + p.Session}, o...)...).Run()
	}
	return execOrFail(tmuxPath, []string{"tmux", "attach-session", "-t", "=" + p.Session}, os.Environ(), errw)
}

// mergeEnv returns base with set applied (replacing same-named entries, never duplicating) and unset removed.
// Duplicates matter: the process that receives them may read the first one, not the last.
func mergeEnv(base, set, unset []string) []string {
	drop := map[string]bool{}
	for _, k := range unset {
		drop[k] = true
	}
	for _, e := range set {
		if i := strings.IndexByte(e, '='); i > 0 {
			drop[e[:i]] = true
		}
	}
	var out []string
	for _, e := range base {
		if i := strings.IndexByte(e, '='); i > 0 && drop[e[:i]] {
			continue
		}
		out = append(out, e)
	}
	return append(out, set...)
}

// sessionEnv is the environment the claude in a new tmux pane gets: the caller's own (virtualenvs, API keys,
// cloud settings) minus tmux's variables, with the chosen account applied.
func sessionEnv(p plan, environ []string) []string {
	var out []string
	for _, e := range mergeEnv(environ, p.Env, p.Unset) {
		k := e
		if i := strings.IndexByte(e, '='); i > 0 {
			k = e[:i]
		}
		if k == "TMUX" || k == "TMUX_PANE" || k == "_" || k == "SHLVL" || k == "OLDPWD" {
			continue
		}
		out = append(out, e)
	}
	return append(out, "SUBLIME_AGENT=claude")
}

// tmuxArgs builds the new-session command. The environment is not put on the command line (anyone on the
// machine can read a command line in /proc, and it would carry API keys): it is written to a private file
// that `xerm exec-env` reads and deletes before it starts claude, so claude runs directly, never through a shell.
func tmuxArgs(p plan, cwd, self, real, envFile string) []string {
	a := []string{"new-session", "-d", "-s", p.Session, "-c", cwd, self, "exec-env", envFile, real}
	return append(a, p.Args...)
}

// writeEnvFile stores env as NUL-separated KEY=VALUE entries in a new file only the user can read.
func writeEnvFile(dir string, env []string) (string, error) {
	f, err := os.CreateTemp(dir, "xerm-env-*")
	if err != nil {
		return "", err
	}
	if err := f.Chmod(0o600); err != nil {
		f.Close()
		os.Remove(f.Name())
		return "", err
	}
	_, err = f.WriteString(strings.Join(env, "\x00") + "\x00")
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		os.Remove(f.Name())
		return "", err
	}
	return f.Name(), nil
}

func init() { commands["exec-env"] = execEnvCmd }

// execEnvCmd is the pane command behind tmuxArgs: `xerm exec-env FILE program args...` loads the environment
// from FILE, deletes FILE, and replaces itself with the program.
func execEnvCmd(args []string, out, errw io.Writer) int {
	if len(args) < 2 || !strings.Contains(filepath.Base(args[0]), "xerm-env-") {
		fmt.Fprintln(errw, "usage: xerm exec-env FILE program [args...] (used by xerm itself)")
		return 2
	}
	b, err := os.ReadFile(args[0])
	_ = os.Remove(args[0])
	if err != nil {
		fmt.Fprintln(errw, "xerm: cannot read the environment file:", err)
		return 1
	}
	env := envFromFile(b)
	return execOrFail(args[1], append([]string{filepath.Base(args[1])}, args[2:]...), env, errw)
}

// uniqueSession appends -2, -3, ... until the name is free.
func uniqueSession(name string, taken func(string) bool) string {
	if !taken(name) {
		return name
	}
	for i := 2; i < 100; i++ {
		if n := fmt.Sprintf("%s-%d", name, i); !taken(n) {
			return n
		}
	}
	return name
}

// envDir is where the private environment file goes: the runtime tmpfs, never the disk.
func envDir() string {
	if d := os.Getenv("XDG_RUNTIME_DIR"); d != "" {
		return d
	}
	return os.TempDir()
}

func execOrFail(path string, argv, env []string, errw io.Writer) int {
	if err := syscall.Exec(path, argv, env); err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 126
	}
	return 0
}

// --- shell integration: a `claude` function so every new terminal session follows the xerm account ---

const (
	beginMark = "# >>> xerm shell integration >>>"
	endMark   = "# <<< xerm shell integration <<<"
)

func shellBlock() string {
	return beginMark + "\n# Start Claude under the account chosen in xerm, in a tmux session xerm can link to.\n" +
		"# Remove this block (or run `xerm shell-init uninstall`) to go back to plain claude.\n" +
		"function claude { if command -v xerm >/dev/null 2>&1; then command xerm claude \"$@\"; else command claude \"$@\"; fi; }\n" + endMark + "\n"
}

func addBlock(rc, block string) string {
	if strings.Contains(rc, beginMark) {
		return rc
	}
	if rc != "" && !strings.HasSuffix(rc, "\n") {
		rc += "\n"
	}
	return rc + block
}

func removeBlock(rc string) string {
	i := strings.Index(rc, beginMark)
	j := strings.Index(rc, endMark)
	if i < 0 || j < i {
		return rc
	}
	return rc[:i] + strings.TrimPrefix(rc[j+len(endMark):], "\n")
}

func init() { commands["shell-init"] = shellInitCmd }

func shellInitCmd(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(out, shellBlock())
		return 0
	}
	home, _ := os.UserHomeDir()
	changed := 0
	for _, f := range []string{".bashrc", ".zshrc"} {
		p := filepath.Join(home, f)
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var next string
		switch args[0] {
		case "install":
			next = addBlock(string(b), shellBlock())
		case "uninstall":
			next = removeBlock(string(b))
		default:
			fmt.Fprintln(errw, "usage: xerm shell-init [install|uninstall]")
			return 2
		}
		if next != string(b) {
			if _, err := os.Stat(p + ".bak-xerm"); err != nil { // keep the very first original, not the latest
				_ = os.WriteFile(p+".bak-xerm", b, 0o600)
			}
			if err := writeFileAtomic(p, []byte(next)); err != nil {
				fmt.Fprintln(errw, "xerm:", err)
				return 1
			}
			changed++
			fmt.Fprintln(out, args[0]+"ed:", p)
		}
	}
	if changed == 0 {
		fmt.Fprintln(out, "nothing to change")
	}
	return 0
}

// isChar reports whether f is a terminal (a character device); stdlib only, no extra dependency.
func isChar(f *os.File) bool {
	fi, err := f.Stat()
	return err == nil && fi.Mode()&os.ModeCharDevice != 0
}

// writeFileAtomic replaces a file without ever leaving it half written: it writes a temporary file next to
// the real one (following a symlink to it), keeps the file's permissions, and renames it into place.
func writeFileAtomic(path string, data []byte) error {
	if real, err := filepath.EvalSymlinks(path); err == nil {
		path = real
	}
	mode := os.FileMode(0o644)
	if fi, err := os.Stat(path); err == nil {
		mode = fi.Mode().Perm()
	}
	f, err := os.CreateTemp(filepath.Dir(path), ".xerm-tmp-*")
	if err != nil {
		return err
	}
	tmp := f.Name()
	_, err = f.Write(data)
	if err == nil {
		err = f.Chmod(mode)
	}
	if err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		os.Remove(tmp)
		return err
	}
	return os.Rename(tmp, path)
}

// envFromFile turns the saved environment into a process environment. tmux sets a few variables for the pane
// itself, which a file written outside tmux cannot know; only those are taken from the current process (the
// rest of its environment would bring back what was removed, such as the old account folder).
func envFromFile(b []byte) []string {
	var env []string
	for _, e := range strings.Split(string(b), "\x00") {
		if e != "" {
			env = append(env, e)
		}
	}
	for _, k := range []string{"TMUX", "TMUX_PANE", "TERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION"} {
		if v, ok := os.LookupEnv(k); ok {
			env = mergeEnv(env, []string{k + "=" + v}, nil)
		}
	}
	return env
}
