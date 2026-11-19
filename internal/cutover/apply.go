// Package cutover replaces the old Sublime agent dashboard with xerm: Apply makes every change reversible
// (each file is backed up, each service state recorded) and Rollback puts it all back.
package cutover

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

// Env is everything Apply and Check touch, injectable for tests.
type Env struct {
	Home       string
	Prefix     string // install prefix, normally ~/.local
	Run        func(name string, args ...string) (string, error)
	Now        func() time.Time
	ConfigDirs []string // Claude config folders to install the usage tap into
	Tap        func(configDir string) error
	Log        func(format string, a ...any)
}

func (e Env) logf(f string, a ...any) {
	if e.Log != nil {
		e.Log(f, a...)
	}
}

func (e Env) dir() string      { return filepath.Join(e.Home, ".local", "share", "xerm", "cutover") }
func (e Env) manifest() string { return filepath.Join(e.dir(), "manifest.json") }
func (e Env) sublimeUser() string {
	return filepath.Join(e.Home, ".config", "sublime-text", "Packages", "User")
}
func (e Env) envFile() string { return filepath.Join(e.Home, ".config", "xerm", "env") }
func (e Env) systemctl(a ...string) (string, error) {
	out, err := e.Run("systemctl", append([]string{"--user"}, a...)...)
	return strings.TrimSpace(out), err
}

type step struct {
	Kind   string `json:"kind"` // file (changed or created) | move (renamed) | service
	Path   string `json:"path"`
	Backup string `json:"backup,omitempty"` // copy of the original, when there was one
	To     string `json:"to,omitempty"`     // move target
	Was    string `json:"was,omitempty"`    // service: "enabled active" etc.
}

type manifest struct {
	At    string `json:"at"`
	Steps []step `json:"steps"`
}

func (m *manifest) save(e Env) error {
	if err := os.MkdirAll(e.dir(), 0o700); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(m, "", "  ")
	tmp := e.manifest() + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, e.manifest())
}

// snapshot records a file that something else is about to change (or create), so rollback can restore or remove it.
func (m *manifest) snapshot(e Env, path string) error {
	old, err := os.ReadFile(path)
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return fmt.Errorf("cannot read %s: %w", path, err)
	}
	st := step{Kind: "file", Path: path}
	if err == nil {
		st.Backup = filepath.Join(e.dir(), "backup", fmt.Sprintf("%02d-%s", len(m.Steps), filepath.Base(path)))
		if err := os.MkdirAll(filepath.Dir(st.Backup), 0o700); err != nil {
			return err
		}
		if err := os.WriteFile(st.Backup, old, 0o600); err != nil {
			return err
		}
	}
	m.Steps = append(m.Steps, st)
	return m.save(e)
}

// changeFile writes new content to path, saving the original first. It records the step so a rollback can undo it.
func (m *manifest) changeFile(e Env, path string, content []byte, mode os.FileMode) error {
	st := step{Kind: "file", Path: path}
	old, rerr := os.ReadFile(path)
	if rerr != nil && !errors.Is(rerr, os.ErrNotExist) {
		return fmt.Errorf("cannot read %s, so it was not changed: %w", path, rerr) // never treat an unreadable file as a new one
	}
	if rerr == nil {
		if string(old) == string(content) {
			return nil
		}
		st.Backup = filepath.Join(e.dir(), "backup", fmt.Sprintf("%02d-%s", len(m.Steps), filepath.Base(path)))
		if err := os.MkdirAll(filepath.Dir(st.Backup), 0o700); err != nil {
			return err
		}
		if err := os.WriteFile(st.Backup, old, 0o600); err != nil {
			return err
		}
	}
	m.Steps = append(m.Steps, st) // recorded before the write so a failed write is still undone
	if err := m.save(e); err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return os.WriteFile(path, content, mode)
}

var (
	keymapLine  = regexp.MustCompile(`"command":\s*"claude_dashboard"`)
	webLine     = regexp.MustCompile(`claude_dashboard_web`)
	captionOld  = regexp.MustCompile(`"caption":\s*"(?:Claude: Agents dashboard|Agents Dashboard)"`)
	envNotifyRe = regexp.MustCompile(`(?m)^XERM_NOTIFY=.*$`)
)

var wholeObject = regexp.MustCompile(`^\s*\{.*\}\s*,?\s*$`)

// rewriteSublimeJSON points the dashboard key and command at xerm and drops the browser-dashboard entries.
// A browser entry is dropped only when it is a whole one-line object; anything else (a minified file, an
// entry spread over several lines) is left alone and reported, so a keymap is never damaged.
func rewriteSublimeJSON(s string, warn func(string)) string {
	var out []string
	for _, l := range strings.Split(s, "\n") {
		if webLine.MatchString(l) {
			if wholeObject.MatchString(l) && strings.Count(l, "{") == 1 {
				continue
			}
			warn("left a hand-formatted line that mentions the browser dashboard; remove it yourself")
		}
		l = captionOld.ReplaceAllString(l, `"caption": "xerm: Open window"`)
		l = keymapLine.ReplaceAllString(l, `"command": "xerm_focus"`)
		out = append(out, l)
	}
	return strings.Join(out, "\n")
}

// Apply installs the cutover. It is safe to run twice (the second run does nothing until a rollback) and a
// failure part-way undoes whatever was already done.
func Apply(e Env) error {
	if _, err := os.Stat(e.manifest()); err == nil {
		e.logf("already applied (run the rollback first to redo it)")
		return nil
	}
	if state, _ := e.systemctl("is-active", "xerm.service"); state != "active" {
		return errors.New("xerm.service is not running; start it first (systemctl --user enable --now xerm.service) so the status bar has something to show")
	}
	m := &manifest{At: e.Now().UTC().Format(time.RFC3339)}
	if err := apply(e, m); err != nil {
		if uerr := undo(e, m); uerr != nil { // keep the record so a rollback can finish the job
			return fmt.Errorf("%w (and some changes could not be undone: %v; run xerm cutover --rollback)", err, uerr)
		}
		_ = os.Remove(e.manifest())
		return fmt.Errorf("%w (everything done so far was undone)", err)
	}
	if err := m.save(e); err != nil {
		return err
	}
	e.restartDaemon() // XERM_NOTIFY is read when the daemon starts
	return nil
}

// restartDaemon makes the running xerm daemon pick up the changed env file. Failure is not fatal: the
// change then applies at the next start.
func (e Env) restartDaemon() {
	if _, err := e.systemctl("try-restart", "xerm.service"); err != nil {
		e.logf("could not restart xerm.service (%v); notifications change at its next start", err)
	}
}

func apply(e Env, m *manifest) error {
	// 1. desktop notifications now come from xerm
	env, eerr := os.ReadFile(e.envFile())
	if eerr != nil && !errors.Is(eerr, os.ErrNotExist) {
		return fmt.Errorf("cannot read %s: %w", e.envFile(), eerr)
	}
	line := "XERM_NOTIFY=1"
	next := string(env)
	if envNotifyRe.MatchString(next) {
		next = envNotifyRe.ReplaceAllString(next, line)
	} else {
		if next != "" && !strings.HasSuffix(next, "\n") {
			next += "\n"
		}
		next += line + "\n"
	}
	if err := m.changeFile(e, e.envFile(), []byte(next), 0o600); err != nil {
		return err
	}
	e.logf("notifications: XERM_NOTIFY=1")

	// 2. Sublime: client, keys, commands, old dashboard
	user := e.sublimeUser()
	if _, err := os.Stat(user); err == nil {
		client, err := os.ReadFile(filepath.Join(e.Prefix, "share", "xerm", "sublime", "xerm_client.py"))
		if err != nil {
			return fmt.Errorf("the Sublime client is not installed (%v); run the installer first", err)
		}
		if err := m.changeFile(e, filepath.Join(user, "xerm_client.py"), client, 0o644); err != nil {
			return err
		}
		for _, f := range []string{"Default (Linux).sublime-keymap", "Default.sublime-commands", "Main.sublime-menu"} {
			p := filepath.Join(user, f)
			if b, err := os.ReadFile(p); err == nil {
				if err := m.changeFile(e, p, []byte(rewriteSublimeJSON(string(b), func(w string) { e.logf("%s: %s", f, w) })), 0o644); err != nil {
					return err
				}
			}
		}
		old := filepath.Join(user, "claude_dashboard.py")
		if _, err := os.Stat(old); err == nil {
			m.Steps = append(m.Steps, step{Kind: "move", Path: old, To: old + ".xerm-disabled"})
			if err := m.save(e); err != nil {
				return err
			}
			if err := os.Rename(old, old+".xerm-disabled"); err != nil {
				return err
			}
		}
		e.logf("Sublime: xerm client installed, Ctrl+Alt+D opens xerm, old dashboard disabled")
	}

	// 3. usage tap in every account that exists
	for _, d := range e.ConfigDirs {
		if _, err := os.Stat(d); err != nil {
			continue
		}
		if e.Tap != nil {
			if err := m.snapshot(e, filepath.Join(d, "settings.json")); err != nil {
				return err
			}
			if err := e.Tap(d); err != nil {
				return fmt.Errorf("could not install the usage tap in %s: %w", d, err)
			}
		}
	}

	// 3b. the desktop panel shows xerm instead of the old agent status
	if err := PanelInstall(e); err != nil {
		e.logf("panel: %v", err)
	} else {
		e.logf("panel: the xerm status applet replaces the old one")
	}

	// 4. the old daemon stops last, once everything else worked
	enabled, _ := e.systemctl("is-enabled", "agentd.service")
	active, _ := e.systemctl("is-active", "agentd.service")
	if enabled == "enabled" || active == "active" {
		m.Steps = append(m.Steps, step{Kind: "service", Path: "agentd.service", Was: enabled + " " + active})
		if err := m.save(e); err != nil {
			return err
		}
		if _, err := e.systemctl("disable", "--now", "agentd.service"); err != nil {
			return fmt.Errorf("could not stop agentd.service: %w", err)
		}
		e.logf("agentd.service stopped and disabled")
	}
	return nil
}

// Rollback undoes the last Apply.
func Rollback(e Env) error {
	b, err := os.ReadFile(e.manifest())
	if err != nil {
		return errors.New("nothing to roll back: no cutover has been applied")
	}
	var m manifest
	if err := json.Unmarshal(b, &m); err != nil {
		return fmt.Errorf("the cutover record is unreadable: %w", err)
	}
	if err := undo(e, &m); err != nil {
		return err
	}
	if err := os.Remove(e.manifest()); err != nil {
		return err
	}
	if err := PanelUninstall(e); err != nil {
		e.logf("panel: %v", err)
	}
	e.restartDaemon()
	return nil
}

func undo(e Env, m *manifest) error {
	var first error
	note := func(err error) {
		if err != nil && first == nil {
			first = err
		}
	}
	for i := len(m.Steps) - 1; i >= 0; i-- {
		s := m.Steps[i]
		switch s.Kind {
		case "file":
			if s.Backup != "" {
				b, err := os.ReadFile(s.Backup)
				if err != nil {
					note(err)
					continue
				}
				note(os.WriteFile(s.Path, b, 0o644))
			} else {
				note(ignoreMissing(os.Remove(s.Path)))
			}
		case "move":
			note(ignoreMissing(os.Rename(s.To, s.Path)))
		case "service":
			f := strings.Fields(s.Was)
			if len(f) == 2 && f[0] == "enabled" && f[1] == "active" {
				_, err := e.systemctl("enable", "--now", s.Path)
				note(err)
			} else if len(f) == 2 {
				if f[0] == "enabled" {
					_, err := e.systemctl("enable", s.Path)
					note(err)
				}
				if f[1] == "active" {
					_, err := e.systemctl("start", s.Path)
					note(err)
				}
			}
		}
	}
	return first
}

func ignoreMissing(err error) error {
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	return err
}
