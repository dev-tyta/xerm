package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"xerm/internal/accounts"
	"xerm/internal/cutover"
	"xerm/internal/ipc"
)

func init() {
	commands["cutover"] = cutoverCmd
	commands["panel"] = panelCmd
}

// panelCmd swaps the desktop panel's old agent status applet for the xerm one (and back).
func panelCmd(args []string, out, errw io.Writer) int {
	e := cutoverEnv(out)
	if len(args) == 1 && args[0] == "install" {
		if err := cutover.PanelInstall(e); err != nil {
			fmt.Fprintln(errw, "xerm:", err)
			return 1
		}
		fmt.Fprintln(out, "The panel now shows xerm status.")
		return 0
	}
	if len(args) == 1 && args[0] == "uninstall" {
		if err := cutover.PanelUninstall(e); err != nil {
			fmt.Fprintln(errw, "xerm:", err)
			return 1
		}
		fmt.Fprintln(out, "The panel shows the old agent status again.")
		return 0
	}
	fmt.Fprintln(errw, "usage: xerm panel install|uninstall")
	return 2
}

const cutoverUsage = `usage: xerm cutover --check      run the parity checklist against the old Sublime dashboard
       xerm cutover --apply      switch to xerm (asks first; --yes skips the question)
       xerm cutover --rollback   put everything back as it was
`

// installTapFor installs the usage status-line tap into one Claude config folder.
func installTapFor(dir string) error {
	settings := filepath.Join(dir, "settings.json")
	if _, err := os.Stat(settings); err != nil {
		if err := os.WriteFile(settings, []byte("{}\n"), 0o600); err != nil {
			return err
		}
	}
	self, err := os.Executable()
	if err != nil {
		return err
	}
	c := exec.Command(self, "tap", "install")
	c.Env = append(os.Environ(), "XERM_CLAUDE_SETTINGS="+settings)
	return c.Run()
}

func cutoverEnv(out io.Writer) cutover.Env {
	home, _ := os.UserHomeDir()
	dirs := []string{filepath.Join(home, ".claude")}
	st := &accounts.Store{Path: filepath.Join(dataDir(), "accounts.json"), Home: home}
	for _, a := range st.List() {
		dirs = append(dirs, a.Dir)
	}
	return cutover.Env{Home: home, Prefix: envOr("XERM_PREFIX", filepath.Join(home, ".local")), Now: time.Now, ConfigDirs: dirs, Tap: installTapFor,
		Run: func(name string, args ...string) (string, error) {
			o, err := exec.Command(name, args...).CombinedOutput()
			return string(o), err
		},
		Log: func(f string, a ...any) { fmt.Fprintf(out, "  "+f+"\n", a...) }}
}

func cutoverCmd(args []string, out, errw io.Writer) int {
	return cutoverWith(cutoverEnv(out), liveProbes(), args, out, errw)
}

func cutoverWith(e cutover.Env, p cutover.Probes, args []string, out, errw io.Writer) int {
	mode, yes := "", false
	for _, a := range args {
		switch a {
		case "--check", "--apply", "--rollback":
			if mode != "" {
				fmt.Fprint(errw, cutoverUsage)
				return 2
			}
			mode = a
		case "--yes":
			yes = true
		default:
			fmt.Fprint(errw, cutoverUsage)
			return 2
		}
	}
	switch mode {
	case "--check":
		bad := 0
		for _, r := range cutover.Check(e, p) {
			mark := map[string]string{"pass": "ok  ", "fail": "FAIL", "skip": "skip"}[r.Status]
			fmt.Fprintf(out, "%s  %-36s %s\n", mark, r.Name, r.Detail)
			if r.Status == "fail" {
				bad++
			}
		}
		if bad > 0 {
			fmt.Fprintf(out, "\n%d check(s) failed.\n", bad)
			return 1
		}
		fmt.Fprintln(out, "\nAll checks passed.")
		return 0
	case "--apply":
		fmt.Fprint(out, "This will:\n  - turn xerm desktop notifications on (XERM_NOTIFY=1)\n  - install the xerm client into Sublime Text and point Ctrl+Alt+D at xerm\n"+
			"  - disable the old claude_dashboard.py (kept as .xerm-disabled)\n  - install the usage tap into your Claude accounts\n  - stop and disable agentd.service\n"+
			"Every changed file is backed up first; `xerm cutover --rollback` undoes it all.\n")
		if !yes {
			fmt.Fprint(out, "Continue? [y/N] ")
			line, _ := bufio.NewReader(stdin).ReadString('\n')
			if s := strings.ToLower(strings.TrimSpace(line)); s != "y" && s != "yes" {
				fmt.Fprintln(out, "Nothing changed.")
				return 1
			}
		}
		if err := cutover.Apply(e); err != nil {
			fmt.Fprintln(errw, "xerm:", err)
			return 1
		}
		fmt.Fprintln(out, "Done. Restart Sublime Text once so it loads the xerm client. Run `xerm cutover --check` to verify.")
		return 0
	case "--rollback":
		if err := cutover.Rollback(e); err != nil {
			fmt.Fprintln(errw, "xerm:", err)
			return 1
		}
		fmt.Fprintln(out, "Rolled back. Restart Sublime Text to load the old dashboard again.")
		return 0
	}
	fmt.Fprint(errw, cutoverUsage)
	return 2
}

func liveProbes() cutover.Probes {
	return cutover.Probes{
		Status: func() ([3]int, time.Duration, error) {
			t0 := time.Now()
			c, err := ipc.Dial(ipc.DefaultSocket())
			if err != nil {
				return [3]int{}, 0, err
			}
			defer c.Close()
			r, err := c.Status()
			return [3]int{r.Counts.Working, r.Counts.Waiting, r.Counts.Done}, time.Since(t0), err
		},
		Focus: func() (time.Duration, bool, error) {
			t0 := time.Now()
			if err := (sysFocus{}).Activate(""); err != nil {
				return 0, false, nil // no window to raise
			}
			return time.Since(t0), true, nil
		},
		Lookup: func(b string) bool { _, err := exec.LookPath(b); return err == nil },
		Usage:  unitUsage,
	}
}

// unitUsage reads a systemd user unit's resident memory and its CPU use over one second.
func unitUsage(unit string) (int, float64, bool) {
	o, err := exec.Command("systemctl", "--user", "show", "-p", "MainPID", "--value", unit).Output()
	pid := strings.TrimSpace(string(o))
	if err != nil || pid == "" || pid == "0" {
		return 0, 0, false
	}
	ticks := func() (int64, bool) {
		b, err := os.ReadFile("/proc/" + pid + "/stat")
		if err != nil {
			return 0, false
		}
		s := string(b)
		f := strings.Fields(s[strings.LastIndex(s, ")")+2:]) // fields after the command name
		var u, k int64
		if len(f) > 12 {
			fmt.Sscan(f[11], &u)
			fmt.Sscan(f[12], &k)
		}
		return u + k, true
	}
	a, ok := ticks()
	if !ok {
		return 0, 0, false
	}
	time.Sleep(time.Second)
	b, _ := ticks()
	cpu := float64(b - a) // clock ticks per second is 100, so ticks used in 1 s equals percent of one CPU
	rss := 0
	if st, err := os.ReadFile("/proc/" + pid + "/status"); err == nil {
		for _, l := range strings.Split(string(st), "\n") {
			if v, ok := strings.CutPrefix(l, "VmRSS:"); ok {
				var kb int
				fmt.Sscan(strings.Fields(v)[0], &kb)
				rss = kb / 1024
			}
		}
	}
	return rss, cpu, true
}
