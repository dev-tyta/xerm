package daemon

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
	"xerm/internal/ipc"
	"xerm/internal/vpn"
)

// fakeWindow plays the xerm window: it polls for a request and answers it.
func fakeWindow(t *testing.T, d *Daemon, answer func(req browserReq) (json.RawMessage, string)) {
	go func() {
		for {
			raw, err := d.Handle("browser.next", nil)
			if err != nil {
				return
			}
			var req browserReq
			b, _ := json.Marshal(raw)
			if json.Unmarshal(b, &req) != nil || req.ID == "" {
				continue
			}
			res, e := answer(req)
			d.Handle("browser.reply", mustJSON(map[string]any{"id": req.ID, "result": res, "error": e}))
		}
	}()
}

func TestAnAgentCallReachesTheWindowAndGetsItsAnswerBack(t *testing.T) {
	d, _, _ := accountDaemon(t)
	fakeWindow(t, d, func(r browserReq) (json.RawMessage, string) {
		if r.Action == "boom" {
			return nil, "page not found"
		}
		return mustJSON(map[string]string{"echo": r.Action + ":" + string(r.Args) + ":" + r.Agent + ":" + r.Session}), ""
	})
	time.Sleep(100 * time.Millisecond)
	raw, err := call(t, d, "browser.call", map[string]any{"action": "open", "args": map[string]string{"url": "https://x.example"}, "agent": "opencode", "session": "s-1"})
	if err != nil || !strings.Contains(string(raw), `open:{\"url\":\"https://x.example\"}:opencode:s-1`) {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
	if _, err := call(t, d, "browser.call", map[string]any{"action": "boom"}); err == nil || err.Error() != "page not found" {
		t.Fatalf("err = %v", err)
	}
}

func TestACallWithNoWindowSaysTheBrowserIsNotOpen(t *testing.T) {
	d, _, _ := accountDaemon(t)
	_, err := call(t, d, "browser.call", map[string]any{"action": "tabs"})
	if err == nil || !strings.Contains(err.Error(), "window is not open") {
		t.Fatalf("err = %v", err)
	}
	raw, _ := call(t, d, "browser.status", nil)
	if !strings.Contains(string(raw), `"open":false`) {
		t.Fatalf("status = %s", raw)
	}
}

func TestSeveralCallsAreAnsweredEachToItsOwnCaller(t *testing.T) {
	d, _, _ := accountDaemon(t)
	fakeWindow(t, d, func(r browserReq) (json.RawMessage, string) { return mustJSON(map[string]string{"a": r.Action}), "" })
	time.Sleep(100 * time.Millisecond)
	done := make(chan string, 4)
	for _, a := range []string{"one", "two", "three"} {
		go func(a string) {
			raw, err := call(t, d, "browser.call", map[string]any{"action": a})
			if err != nil {
				done <- "err " + err.Error()
				return
			}
			done <- a + "=" + string(raw)
		}(a)
	}
	for i := 0; i < 3; i++ {
		s := <-done
		parts := strings.SplitN(s, "=", 2)
		if len(parts) != 2 || !strings.Contains(parts[1], `"a":"`+parts[0]+`"`) {
			t.Fatalf("a caller got the wrong answer: %s", s)
		}
	}
}

func TestVPNShowsInTheReplyAndThePanelOnlyWhileOnOrConnecting(t *testing.T) {
	d, _, _ := accountDaemon(t)
	if d.vpnState() != nil {
		t.Fatal("no VPN manager: nothing to show")
	}
	m := &vpn.Manager{Dir: t.TempDir()}
	d.VPN = m
	if d.vpnState() != nil {
		t.Fatal("off must not show")
	}
	tb := topBar(ipc.Reply{VPN: &ipc.VPNState{State: "on", Name: "Germany"}}, "")
	if tb.VPN != "Germany" {
		t.Fatalf("panel vpn = %q", tb.VPN)
	}
	if topBar(ipc.Reply{VPN: &ipc.VPNState{State: "connecting", Name: "Germany"}}, "").VPN != "" {
		t.Fatal("the panel shows the VPN only once connected")
	}
}
