package cutover

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

const (
	oldApplet = "agent-status@testys"
	newApplet = "xerm-status@testys"
)

func (e Env) panelMarker() string { return filepath.Join(e.dir(), "panel-swapped") }

func (e Env) enabledApplets() (string, error) {
	out, err := e.Run("gsettings", "get", "org.cinnamon", "enabled-applets")
	return strings.TrimSpace(out), err
}

// PanelInstall puts the xerm status applet in the Cinnamon panel where the old agent-status applet sat
// (same position). The applet files are copied first; the panel setting is edited by swapping one name, and
// PanelUninstall swaps it back, so changes you make to the panel in between are kept.
func PanelInstall(e Env) error {
	src := filepath.Join(e.Prefix, "share", "xerm", "cinnamon", newApplet)
	dst := filepath.Join(e.Home, ".local", "share", "cinnamon", "applets", newApplet)
	if err := os.MkdirAll(dst, 0o755); err != nil {
		return err
	}
	for _, f := range []string{"applet.js", "metadata.json"} {
		b, err := os.ReadFile(filepath.Join(src, f))
		if err != nil {
			return fmt.Errorf("the xerm panel applet is not installed (%v); run the installer first", err)
		}
		if err := os.WriteFile(filepath.Join(dst, f), b, 0o644); err != nil {
			return err
		}
	}
	cur, err := e.enabledApplets()
	if err != nil {
		return errors.New("could not read the panel setting (is this a Cinnamon session?)")
	}
	if strings.Contains(cur, ":"+newApplet+":") {
		return nil // already there
	}
	if !strings.Contains(cur, ":"+oldApplet+":") {
		return errors.New("the old agent status applet is not in your panel; add \"xerm\" from the panel's Applets menu")
	}
	if err := os.MkdirAll(e.dir(), 0o700); err != nil {
		return err
	}
	if err := os.WriteFile(e.panelMarker(), []byte("1\n"), 0o600); err != nil {
		return err
	}
	if _, err := e.Run("gsettings", "set", "org.cinnamon", "enabled-applets", strings.Replace(cur, ":"+oldApplet+":", ":"+newApplet+":", 1)); err != nil {
		_ = os.Remove(e.panelMarker())
		return fmt.Errorf("could not change the panel: %w", err)
	}
	return nil
}

// PanelUninstall puts the old applet back in the panel, if PanelInstall swapped it.
func PanelUninstall(e Env) error {
	if _, err := os.Stat(e.panelMarker()); err != nil {
		return nil // nothing was swapped
	}
	cur, err := e.enabledApplets()
	if err != nil {
		return errors.New("could not read the panel setting")
	}
	if strings.Contains(cur, ":"+newApplet+":") {
		if _, err := e.Run("gsettings", "set", "org.cinnamon", "enabled-applets", strings.Replace(cur, ":"+newApplet+":", ":"+oldApplet+":", 1)); err != nil {
			return fmt.Errorf("could not change the panel: %w", err)
		}
	}
	return os.Remove(e.panelMarker())
}
