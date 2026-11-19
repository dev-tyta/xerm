package cutover

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const layout = "['panel2:left:0:menu@cinnamon.org:0', 'panel2:right:0:agent-status@testys:16', 'panel2:right:1:sysmon@testys:18']"

func panelEnv(t *testing.T) (Env, *string, *[]string) {
	home := t.TempDir()
	write(t, filepath.Join(home, ".local/share/xerm/cinnamon/xerm-status@testys/applet.js"), "// applet\n")
	write(t, filepath.Join(home, ".local/share/xerm/cinnamon/xerm-status@testys/metadata.json"), "{}\n")
	cur := layout
	var calls []string
	e := Env{Home: home, Prefix: filepath.Join(home, ".local"), Now: time.Now,
		Run: func(name string, args ...string) (string, error) {
			calls = append(calls, name+" "+strings.Join(args, " "))
			if name == "gsettings" && args[0] == "get" {
				return cur + "\n", nil
			}
			if name == "gsettings" && args[0] == "set" {
				cur = args[3]
			}
			return "", nil
		}}
	return e, &cur, &calls
}

func TestPanelSwapsTheOldAppletForXermInTheSameSlotAndBack(t *testing.T) {
	e, cur, _ := panelEnv(t)
	if err := PanelInstall(e); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(*cur, "'panel2:right:0:xerm-status@testys:16'") || strings.Contains(*cur, "agent-status") || !strings.Contains(*cur, "sysmon@testys:18") {
		t.Fatalf("layout = %s", *cur)
	}
	if read(t, filepath.Join(e.Home, ".local/share/cinnamon/applets/xerm-status@testys/applet.js")) != "// applet\n" {
		t.Fatal("applet files not copied")
	}
	if err := PanelInstall(e); err != nil { // idempotent
		t.Fatal(err)
	}
	*cur = strings.Replace(*cur, "'panel2:right:1:sysmon@testys:18'", "'panel2:right:1:sysmon@testys:18', 'panel2:right:2:extra@x:20'", 1) // the user edits the panel meanwhile
	if err := PanelUninstall(e); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(*cur, "agent-status@testys:16") || strings.Contains(*cur, "xerm-status") || !strings.Contains(*cur, "extra@x:20") {
		t.Fatalf("layout after undo = %s", *cur)
	}
	if err := PanelUninstall(e); err != nil { // nothing left to undo
		t.Fatal(err)
	}
}

func TestPanelInstallExplainsWhenThereIsNothingToSwap(t *testing.T) {
	e, cur, _ := panelEnv(t)
	*cur = "['panel2:left:0:menu@cinnamon.org:0']"
	if err := PanelInstall(e); err == nil || !strings.Contains(err.Error(), "Applets menu") {
		t.Fatalf("err = %v", err)
	}
}

func TestPanelInstallNeedsTheAppletFilesAndAGsettingsSession(t *testing.T) {
	e, _, _ := panelEnv(t)
	os.RemoveAll(filepath.Join(e.Home, ".local/share/xerm/cinnamon"))
	if err := PanelInstall(e); err == nil || !strings.Contains(err.Error(), "installer") {
		t.Fatalf("err = %v", err)
	}
	e2, _, _ := panelEnv(t)
	e2.Run = func(string, ...string) (string, error) { return "", errors.New("no dbus") }
	if err := PanelInstall(e2); err == nil || !strings.Contains(err.Error(), "Cinnamon") {
		t.Fatalf("err = %v", err)
	}
}

func TestCutoverApplyAndRollbackHandleThePanelToo(t *testing.T) {
	e, sys, _ := setup(t)
	write(t, filepath.Join(e.Home, ".local/share/xerm/cinnamon/xerm-status@testys/applet.js"), "// applet\n")
	write(t, filepath.Join(e.Home, ".local/share/xerm/cinnamon/xerm-status@testys/metadata.json"), "{}\n")
	cur := layout
	base := e.Run
	e.Run = func(name string, args ...string) (string, error) {
		if name == "gsettings" {
			if args[0] == "get" {
				return cur, nil
			}
			cur = args[3]
			return "", nil
		}
		return base(name, args...)
	}
	_ = sys
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(cur, "xerm-status@testys:16") {
		t.Fatalf("panel not swapped by apply: %s", cur)
	}
	if err := Rollback(e); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(cur, "agent-status@testys:16") {
		t.Fatalf("panel not restored by rollback: %s", cur)
	}
}
