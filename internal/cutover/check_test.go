package cutover

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func goodProbes() Probes {
	return Probes{
		Status: func() ([3]int, time.Duration, error) { return [3]int{1, 0, 8}, 4 * time.Millisecond, nil },
		Focus:  func() (time.Duration, bool, error) { return 40 * time.Millisecond, true, nil },
		Lookup: func(string) bool { return true },
		Usage: func(unit string) (int, float64, bool) {
			if unit == "agentd.service" {
				return 30, 0.5, true
			}
			return 20, 0.2, true
		},
	}
}

func byName(rs []Result) map[string]Result {
	m := map[string]Result{}
	for _, r := range rs {
		m[r.Name] = r
	}
	return m
}

func appliedSetup(t *testing.T) (Env, *fakeSys, string) {
	e, sys, user := setup(t)
	write(t, filepath.Join(user, "workspace.py"), "class WorkspaceClaudeSendCommand: pass\n")
	if err := Apply(e); err != nil {
		t.Fatal(err)
	}
	return e, sys, user
}

func TestCheckPassesAfterApply(t *testing.T) {
	e, sys, _ := appliedSetup(t)
	sys.states["agentd.service"] = "disabled inactive"
	rs := Check(e, goodProbes())
	if len(rs) != 7 {
		t.Fatalf("%d results", len(rs))
	}
	for _, r := range rs {
		if r.Status != "pass" {
			t.Errorf("%s: %s: %s", r.Name, r.Status, r.Detail)
		}
	}
	if r := byName(rs)["Status bar"]; !strings.Contains(r.Detail, "Agents ▶1 ⚠0 ✔8") {
		t.Fatalf("detail = %q", r.Detail)
	}
}

func TestCheckBeforeApplyShowsWhatIsLeft(t *testing.T) {
	e, _, user := setup(t)
	write(t, filepath.Join(user, "workspace.py"), "class WorkspaceClaudeSendCommand: pass\n")
	m := byName(Check(e, goodProbes()))
	if m["Status bar"].Status != "fail" || !strings.Contains(m["Status bar"].Detail, "not installed") {
		t.Fatalf("%+v", m["Status bar"])
	}
	if m["Ctrl+Alt+D opens xerm"].Status != "fail" {
		t.Fatalf("%+v", m["Ctrl+Alt+D opens xerm"])
	}
	if m["One notification per change"].Status != "fail" {
		t.Fatalf("%+v", m["One notification per change"])
	}
}

func TestBothDaemonsNotifyingIsADuplicateFailure(t *testing.T) {
	e, sys, _ := appliedSetup(t)
	sys.states["agentd.service"] = "enabled active"
	if r := byName(Check(e, goodProbes()))["One notification per change"]; r.Status != "fail" || !strings.Contains(r.Detail, "agentd") {
		t.Fatalf("%+v", r)
	}
}

func TestCheckReportsFailuresAndSkips(t *testing.T) {
	e, sys, _ := appliedSetup(t)
	sys.states["agentd.service"] = "disabled inactive"
	p := goodProbes()
	p.Status = func() ([3]int, time.Duration, error) { return [3]int{}, 0, errors.New("no socket") }
	p.Focus = func() (time.Duration, bool, error) { return 0, false, nil }
	p.Lookup = func(string) bool { return false }
	p.Usage = func(unit string) (int, float64, bool) {
		if unit == "xerm.service" {
			return 90, 9, true
		}
		return 0, 0, false
	}
	m := byName(Check(e, p))
	if m["Status bar"].Status != "fail" || !strings.Contains(m["Status bar"].Detail, "not reachable") {
		t.Fatalf("%+v", m["Status bar"])
	}
	if m["Ctrl+Alt+D opens xerm"].Status != "skip" {
		t.Fatalf("%+v", m["Ctrl+Alt+D opens xerm"])
	}
	if m["Click an agent to open it"].Status != "fail" {
		t.Fatalf("%+v", m["Click an agent to open it"])
	}
	if m["Idle CPU and memory"].Status != "fail" {
		t.Fatalf("%+v", m["Idle CPU and memory"])
	}
	p.Focus = func() (time.Duration, bool, error) { return 450 * time.Millisecond, true, nil }
	if m := byName(Check(e, p)); m["Ctrl+Alt+D opens xerm"].Status != "fail" || !strings.Contains(m["Ctrl+Alt+D opens xerm"].Detail, "450") {
		t.Fatalf("%+v", m["Ctrl+Alt+D opens xerm"])
	}
}

func TestIdleUsageIsComparedWithTheOldDaemonWhenItRuns(t *testing.T) {
	e, _, _ := appliedSetup(t)
	p := goodProbes()
	p.Usage = func(unit string) (int, float64, bool) {
		if unit == "agentd.service" {
			return 20, 0.5, true
		}
		return 35, 0.2, true // xerm uses more memory than the old dashboard
	}
	if r := byName(Check(e, p))["Idle CPU and memory"]; r.Status != "fail" || !strings.Contains(r.Detail, "35 MB") {
		t.Fatalf("%+v", r)
	}
	_ = os.Stdout
}
