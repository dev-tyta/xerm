package cutover

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type fakeSys struct {
	calls  []string
	states map[string]string // unit -> "enabled active", "enabled inactive", "disabled inactive"
	fail   string
}

func (f *fakeSys) run(name string, args ...string) (string, error) {
	c := name + " " + strings.Join(args, " ")
	f.calls = append(f.calls, c)
	if f.fail != "" && strings.Contains(c, f.fail) {
		return "", errors.New("boom")
	}
	if name == "systemctl" && len(args) >= 3 {
		unit := args[len(args)-1]
		switch args[1] {
		case "is-enabled":
			return strings.Fields(f.states[unit])[0], nil
		case "is-active":
			return strings.Fields(f.states[unit])[1], nil
		case "disable":
			f.states[unit] = "disabled inactive"
		case "enable":
			f.states[unit] = "enabled " + strings.Fields(f.states[unit])[1]
		case "start":
			f.states[unit] = strings.Fields(f.states[unit])[0] + " active"
		case "stop":
			f.states[unit] = strings.Fields(f.states[unit])[0] + " inactive"
		}
		if args[1] == "disable" && len(args) >= 4 && args[2] == "--now" {
			f.states[unit] = "disabled inactive"
		}
		if args[1] == "enable" && len(args) >= 4 && args[2] == "--now" {
			f.states[unit] = "enabled active"
		}
	}
	return "", nil
}

func write(t *testing.T, p, s string) {
	t.Helper()
	os.MkdirAll(filepath.Dir(p), 0o755)
	if err := os.WriteFile(p, []byte(s), 0o644); err != nil {
		t.Fatal(err)
	}
}

func read(t *testing.T, p string) string {
	t.Helper()
	b, err := os.ReadFile(p)
	if err != nil {
		return "<missing>"
	}
	return string(b)
}

func setup(t *testing.T) (Env, *fakeSys, string) {
	home := t.TempDir()
	user := filepath.Join(home, ".config/sublime-text/Packages/User")
	write(t, filepath.Join(user, "claude_dashboard.py"), "# old dashboard\n")
	write(t, filepath.Join(user, "Default (Linux).sublime-keymap"), "[\n\t{ \"keys\": [\"ctrl+alt+d\"], \"command\": \"claude_dashboard\" },\n\t{ \"keys\": [\"ctrl+alt+b\"], \"command\": \"claude_dashboard_web\" },\n\t{ \"keys\": [\"ctrl+alt+r\"], \"command\": \"workspace_ram_report\" }\n]\n")
	write(t, filepath.Join(user, "Default.sublime-commands"), "[\n\t{ \"caption\": \"Claude: Agents dashboard\", \"command\": \"claude_dashboard\" },\n\t{ \"caption\": \"Claude: Agents dashboard in browser\", \"command\": \"claude_dashboard_web\" },\n\t{ \"caption\": \"Claude: Clear edit highlights\", \"command\": \"claude_clear_edits\" }\n]\n")
	write(t, filepath.Join(home, ".local/share/xerm/sublime/xerm_client.py"), "# new client xerm not running\n")
	write(t, filepath.Join(home, ".config/xerm/env"), "OTHER=1\nXERM_NOTIFY=0\n")
	write(t, filepath.Join(home, ".claude/settings.json"), "{}\n")
	sys := &fakeSys{states: map[string]string{"agentd.service": "enabled active", "xerm.service": "enabled active"}}
	var taps []string
	e := Env{Home: home, Prefix: filepath.Join(home, ".local"), Run: sys.run, Now: func() time.Time { return time.Unix(1_800_000_000, 0) },
		ConfigDirs: []string{filepath.Join(home, ".claude"), filepath.Join(home, ".claude-work")},
		Tap:        func(dir string) error { taps = append(taps, dir); return nil }}
	t.Cleanup(func() { _ = taps })
	return e, sys, user
}

func TestApplyDoesEveryStepAndRollbackRestoresEverything(t *testing.T) {
	e, sys, user := setup(t)
	var taps []string
	e.Tap = func(dir string) error { taps = append(taps, dir); return nil }
	keymap, commands := filepath.Join(user, "Default (Linux).sublime-keymap"), filepath.Join(user, "Default.sublime-commands")
	beforeKeymap, beforeCommands := read(t, keymap), read(t, commands)

	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	if got := read(t, filepath.Join(user, "xerm_client.py")); !strings.Contains(got, "new client") {
		t.Fatalf("client not installed: %q", got)
	}
	if _, err := os.Stat(filepath.Join(user, "claude_dashboard.py")); err == nil {
		t.Fatal("old dashboard still active")
	}
	if read(t, filepath.Join(user, "claude_dashboard.py.xerm-disabled")) != "# old dashboard\n" {
		t.Fatal("old dashboard not kept as .xerm-disabled")
	}
	km := read(t, keymap)
	if !strings.Contains(km, `"command": "xerm_focus"`) || strings.Contains(km, "claude_dashboard") || !strings.Contains(km, "workspace_ram_report") {
		t.Fatalf("keymap = %s", km)
	}
	cm := read(t, commands)
	if !strings.Contains(cm, `"command": "xerm_focus"`) || strings.Contains(cm, "claude_dashboard") || !strings.Contains(cm, "claude_clear_edits") {
		t.Fatalf("commands = %s", cm)
	}
	if env := read(t, filepath.Join(e.Home, ".config/xerm/env")); !strings.Contains(env, "XERM_NOTIFY=1") || !strings.Contains(env, "OTHER=1") || strings.Contains(env, "XERM_NOTIFY=0") {
		t.Fatalf("env = %q", env)
	}
	if sys.states["agentd.service"] != "disabled inactive" || sys.states["xerm.service"] != "enabled active" {
		t.Fatalf("states = %v", sys.states)
	}
	if len(taps) != 1 || !strings.HasSuffix(taps[0], ".claude") { // only config dirs that exist
		t.Fatalf("taps = %v", taps)
	}

	if err := Apply(e); err != nil { // idempotent: a second run changes nothing and keeps the first backup
		t.Fatal(err)
	}

	if err := Rollback(e); err != nil {
		t.Fatal(err)
	}
	if read(t, keymap) != beforeKeymap || read(t, commands) != beforeCommands {
		t.Fatal("keymap/commands not restored byte for byte")
	}
	if read(t, filepath.Join(user, "claude_dashboard.py")) != "# old dashboard\n" {
		t.Fatal("old dashboard not restored")
	}
	if _, err := os.Stat(filepath.Join(user, "xerm_client.py")); err == nil {
		t.Fatal("xerm_client.py left behind")
	}
	if read(t, filepath.Join(e.Home, ".config/xerm/env")) != "OTHER=1\nXERM_NOTIFY=0\n" {
		t.Fatal("env not restored")
	}
	if sys.states["agentd.service"] != "enabled active" {
		t.Fatalf("agentd not restored: %v", sys.states)
	}
}

func TestAFailureHalfWayUndoesWhatWasDone(t *testing.T) {
	e, sys, user := setup(t)
	sys.fail = "disable --now agentd.service"
	before := read(t, filepath.Join(user, "Default (Linux).sublime-keymap"))
	if err := Apply(e); err == nil {
		t.Fatal("expected an error")
	}
	if read(t, filepath.Join(user, "Default (Linux).sublime-keymap")) != before || read(t, filepath.Join(user, "claude_dashboard.py")) != "# old dashboard\n" {
		t.Fatal("a failed apply left changes behind")
	}
	if _, err := os.Stat(filepath.Join(user, "xerm_client.py")); err == nil {
		t.Fatal("client left behind")
	}
}

func TestApplyRefusesWhenTheXermServiceIsNotRunning(t *testing.T) {
	e, sys, user := setup(t)
	sys.states["xerm.service"] = "enabled inactive"
	if err := Apply(e); err == nil || !strings.Contains(err.Error(), "xerm.service") {
		t.Fatalf("err = %v", err)
	}
	if sys.states["agentd.service"] != "enabled active" {
		t.Fatal("stopped agentd although xerm is not running")
	}
	if read(t, filepath.Join(user, "claude_dashboard.py")) != "# old dashboard\n" {
		t.Fatal("touched files")
	}
}

func TestApplyWorksWithoutSublimeOrAgentd(t *testing.T) {
	e, sys, _ := setup(t)
	os.RemoveAll(filepath.Join(e.Home, ".config/sublime-text"))
	delete(sys.states, "agentd.service")
	sys.states["agentd.service"] = "disabled inactive"
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	if err := Rollback(e); err != nil {
		t.Fatal(err)
	}
}

func TestRollbackWithoutAnApplyIsAnError(t *testing.T) {
	e, _, _ := setup(t)
	if err := Rollback(e); err == nil {
		t.Fatal("expected an error")
	}
}

func TestAnUnreadableEnvFileIsNeverDeletedByAFailedApply(t *testing.T) { // review 1
	e, _, _ := setup(t)
	env := filepath.Join(e.Home, ".config/xerm/env")
	os.Chmod(env, 0)
	defer os.Chmod(env, 0o644)
	if os.Geteuid() == 0 {
		t.Skip("root reads everything")
	}
	if err := Apply(e); err == nil {
		t.Fatal("expected an error")
	}
	os.Chmod(env, 0o644)
	if read(t, env) != "OTHER=1\nXERM_NOTIFY=0\n" {
		t.Fatalf("env = %q", read(t, env))
	}
}

func TestApplyAndRollbackRestartTheDaemonSoNotificationsFollow(t *testing.T) { // review 2
	e, sys, _ := setup(t)
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	restarts := func() int {
		n := 0
		for _, c := range sys.calls {
			if strings.Contains(c, "try-restart xerm.service") {
				n++
			}
		}
		return n
	}
	if restarts() != 1 {
		t.Fatalf("calls = %v", sys.calls)
	}
	if err := Rollback(e); err != nil {
		t.Fatal(err)
	}
	if restarts() != 2 {
		t.Fatalf("rollback did not restart the daemon: %v", sys.calls)
	}
}

func TestHandFormattedKeymapsAreNeverDamaged(t *testing.T) { // review 3
	mini := `[{"keys":["ctrl+alt+b"],"command":"claude_dashboard_web"},{"keys":["ctrl+alt+r"],"command":"workspace_ram_report"}]`
	var warned []string
	if got := rewriteSublimeJSON(mini, func(w string) { warned = append(warned, w) }); got != mini || len(warned) != 1 {
		t.Fatalf("got %q warned %v", got, warned)
	}
	multi := "[\n\t{\n\t\t\"keys\": [\"ctrl+alt+b\"],\n\t\t\"command\": \"claude_dashboard_web\"\n\t}\n]\n"
	if got := rewriteSublimeJSON(multi, func(string) {}); got != multi {
		t.Fatalf("multi-line entry damaged: %q", got)
	}
}

func TestTheSublimeMenuIsPointedAtXermToo(t *testing.T) { // review 3
	e, _, user := setup(t)
	menu := filepath.Join(user, "Main.sublime-menu")
	write(t, menu, "[\n\t{ \"caption\": \"Agents Dashboard\", \"command\": \"claude_dashboard\" },\n\t{ \"caption\": \"Agents Dashboard in Browser\", \"command\": \"claude_dashboard_web\" },\n\t{ \"caption\": \"New Session Here\", \"command\": \"workspace_claude_new\" }\n]\n")
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	got := read(t, menu)
	if strings.Contains(got, "claude_dashboard") || !strings.Contains(got, `"caption": "xerm: Open window", "command": "xerm_focus"`) || !strings.Contains(got, "workspace_claude_new") {
		t.Fatalf("menu = %s", got)
	}
	Rollback(e)
	if !strings.Contains(read(t, menu), "claude_dashboard_web") {
		t.Fatal("menu not restored")
	}
}

func TestTheUsageTapIsUndoneByRollbackIncludingCreatedFiles(t *testing.T) { // review 4
	e, _, _ := setup(t)
	work := filepath.Join(e.Home, ".claude-work")
	os.MkdirAll(work, 0o755) // exists, but has no settings.json yet
	e.ConfigDirs = []string{filepath.Join(e.Home, ".claude"), work}
	e.Tap = func(dir string) error {
		p := filepath.Join(dir, "settings.json")
		b, _ := os.ReadFile(p)
		return os.WriteFile(p, append(b, []byte("TAPPED")...), 0o644)
	}
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(read(t, filepath.Join(work, "settings.json")), "TAPPED") {
		t.Fatal("tap not applied")
	}
	if err := Rollback(e); err != nil {
		t.Fatal(err)
	}
	if read(t, filepath.Join(e.Home, ".claude/settings.json")) != "{}\n" {
		t.Fatalf("settings not restored: %q", read(t, filepath.Join(e.Home, ".claude/settings.json")))
	}
	if _, err := os.Stat(filepath.Join(work, "settings.json")); err == nil {
		t.Fatal("a settings.json created by the tap was left behind")
	}
}

func TestAFailedUndoKeepsTheRecordSoRollbackCanFinish(t *testing.T) { // review minor
	e, sys, _ := setup(t)
	sys.fail = "disable --now agentd.service"
	e.Tap = func(string) error { return nil }
	// make the undo fail too: the service step is recorded, and re-enabling it fails
	sys.fail = "--now agentd.service"
	if err := Apply(e); err == nil || !strings.Contains(err.Error(), "could not be undone") {
		t.Fatalf("err = %v", err)
	}
	if _, err := os.Stat(e.manifest()); err != nil {
		t.Fatal("the record was deleted although the undo was incomplete")
	}
}
