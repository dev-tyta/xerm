package cutover

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

// Result is one line of the parity checklist. Status is "pass", "fail" or "skip" (could not be measured now).
type Result struct {
	Name   string `json:"name"`
	Status string `json:"status"`
	Detail string `json:"detail"`
}

// Probes are the live measurements Check needs (fakes in tests).
type Probes struct {
	Status func() (counts [3]int, took time.Duration, err error)           // working, waiting, done from the daemon
	Focus  func() (took time.Duration, windowRunning bool, err error)      // raise the window; how long it took
	Lookup func(binary string) bool                                        // is the binary on PATH
	Usage  func(unit string) (rssMB int, cpuPercent float64, running bool) // a systemd user unit's idle cost
}

func res(name string, ok bool, detail string) Result {
	s := "pass"
	if !ok {
		s = "fail"
	}
	return Result{name, s, detail}
}

var ctrlAltD = regexp.MustCompile(`ctrl\+alt\+d"\s*\]\s*,\s*"command":\s*"xerm_focus"`)

// Check runs the parity checklist against the old Sublime dashboard. It changes nothing (it does raise
// the xerm window, to time it).
func Check(e Env, p Probes) []Result {
	user := e.sublimeUser()
	read := func(parts ...string) string {
		b, _ := os.ReadFile(filepath.Join(parts...))
		return string(b)
	}
	clientInstalled := read(user, "xerm_client.py") != ""
	var out []Result

	// a. status bar
	counts, took, err := p.Status()
	switch {
	case err != nil:
		out = append(out, res("Status bar", false, "the xerm daemon is not reachable"))
	case took > 3*time.Second:
		out = append(out, res("Status bar", false, fmt.Sprintf("answered in %d ms; the bar must update within 3 s", took.Milliseconds())))
	case !clientInstalled:
		out = append(out, res("Status bar", false, fmt.Sprintf("daemon answers (Agents ▶%d ⚠%d ✔%d in %d ms) but the Sublime client is not installed", counts[0], counts[1], counts[2], took.Milliseconds())))
	default:
		out = append(out, res("Status bar", true, fmt.Sprintf("Agents ▶%d ⚠%d ✔%d in %d ms", counts[0], counts[1], counts[2], took.Milliseconds())))
	}

	// b. Ctrl+Alt+D
	keys := ctrlAltD.MatchString(read(user, "Default (Linux).sublime-keymap"))
	ft, running, ferr := p.Focus()
	switch {
	case !keys:
		out = append(out, res("Ctrl+Alt+D opens xerm", false, "the key still runs the old dashboard"))
	case ferr != nil:
		out = append(out, res("Ctrl+Alt+D opens xerm", false, ferr.Error()))
	case !running:
		out = append(out, Result{"Ctrl+Alt+D opens xerm", "skip", "key is mapped; the window is not open, so its speed was not timed"})
	case ft > 300*time.Millisecond:
		out = append(out, res("Ctrl+Alt+D opens xerm", false, fmt.Sprintf("took %d ms (limit 300 ms)", ft.Milliseconds())))
	default:
		out = append(out, res("Ctrl+Alt+D opens xerm", true, fmt.Sprintf("%d ms", ft.Milliseconds())))
	}

	// c. click-to-open
	out = append(out, res("Click an agent to open it", p.Lookup("subl"), map[bool]string{true: "subl is available", false: "subl is not on PATH"}[p.Lookup("subl")]))

	// d. notifications
	notify := regexp.MustCompile(`(?m)^XERM_NOTIFY=1\s*$`).MatchString(read(e.envFile()))
	enabled, _ := e.systemctl("is-active", "agentd.service")
	switch {
	case !notify:
		out = append(out, res("One notification per change", false, "xerm notifications are off (XERM_NOTIFY is not 1)"))
	case enabled == "active":
		out = append(out, res("One notification per change", false, "agentd is still running and would notify too: duplicates"))
	default:
		out = append(out, res("One notification per change", true, "only xerm notifies"))
	}

	// e. send file
	out = append(out, res("Send file or selection to an agent", strings.Contains(read(user, "workspace.py"), "WorkspaceClaudeSendCommand"), "workspace.py provides the command"))

	// f. idle cost
	xmb, xcpu, xok := p.Usage("xerm.service")
	omb, ocpu, ook := p.Usage("agentd.service")
	switch {
	case !xok:
		out = append(out, res("Idle CPU and memory", false, "could not measure the xerm daemon"))
	case ook:
		out = append(out, res("Idle CPU and memory", xmb <= omb && xcpu <= ocpu+1,
			fmt.Sprintf("xerm %d MB, %.1f%% CPU; old dashboard %d MB, %.1f%% CPU", xmb, xcpu, omb, ocpu)))
	default:
		out = append(out, res("Idle CPU and memory", xmb <= 40 && xcpu <= 3,
			fmt.Sprintf("xerm %d MB, %.1f%% CPU (old dashboard is not running; compared with the 40 MB, 3%% budget)", xmb, xcpu)))
	}

	// g. xerm not running
	client := read(user, "xerm_client.py")
	if client == "" {
		client = read(e.Prefix, "share", "xerm", "sublime", "xerm_client.py")
	}
	out = append(out, res("\"xerm not running\" state", strings.Contains(client, "xerm not running"), "the Sublime client shows it when the daemon is down"))
	return out
}
