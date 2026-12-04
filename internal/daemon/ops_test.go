package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"xerm/internal/approve"
	"xerm/internal/panes"
	"xerm/internal/session"
	"xerm/internal/store"
)

type fakeRun struct {
	mu       sync.Mutex
	calls    []string
	list     string // output of tmux list-panes
	attached string // output of tmux display-message #{session_attached}
}

func (f *fakeRun) Output(name string, args ...string) ([]byte, error) {
	f.mu.Lock()
	f.calls = append(f.calls, name+" "+strings.Join(args, " "))
	f.mu.Unlock()
	if name == "tmux" && len(args) > 0 && args[0] == "list-panes" {
		return []byte(f.list), nil
	}
	if name == "tmux" && len(args) > 0 && args[0] == "display-message" {
		if f.attached == "" {
			return []byte("0\n"), nil
		}
		return []byte(f.attached + "\n"), nil
	}
	return nil, nil
}

type fakeTmux struct {
	text string
	sent [][]string
}

func (f *fakeTmux) Capture(string) (string, error) { return f.text, nil }
func (f *fakeTmux) SendKeys(t string, keys ...string) error {
	f.sent = append(f.sent, append([]string{t}, keys...))
	return nil
}

const promptText = `╭──────────────────────────╮
│ Bash command             │
│   go test ./...          │
│                          │
│ Do you want to proceed?  │
│ ❯ 1. Yes                 │
│   2. No                  │
╰──────────────────────────╯
`

// opsDaemon builds a daemon with one drop-in agent "agent1" mapped to tmux session sub-x-1.
func opsDaemon(t *testing.T, managed bool) (*Daemon, *fakeTmux, *fakeRun) {
	t.Helper()
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "a.json"), []byte(`{"agent":"x","id":"agent1","cwd":"/p","status":"waiting","updated":1999995}`), 0o644)
	reg := filepath.Join(t.TempDir(), "panes.json")
	if managed {
		os.WriteFile(reg, []byte(`{"panes":[{"tmux":"sub-x-1","sid":"agent1"}]}`), 0o644)
	}
	run, tm := &fakeRun{list: "sub-x-1|%1|1\n"}, &fakeTmux{text: promptText}
	d := &Daemon{
		Store: store.New(t.TempDir(), drop), Hours: 12, Cmd: run,
		Panes:     &panes.Resolver{ProcRoot: t.TempDir(), Run: run, RegistryPath: reg},
		Approvals: &approve.Engine{Tmux: tm, LogPath: filepath.Join(t.TempDir(), "a.jsonl"), AllowBulk: true},
	}
	d.Tick(time.Unix(2_000_000, 0), false)
	return d, tm, run
}

func args(v any) json.RawMessage { b, _ := json.Marshal(v); return b }

func TestOpPanesReturnsManagedAgents(t *testing.T) {
	d, _, _ := opsDaemon(t, true)
	res, err := d.Handle("panes", nil)
	if err != nil {
		t.Fatal(err)
	}
	if m, ok := res.(map[string]panes.Pane); !ok || m["agent1"].Tmux != "sub-x-1" {
		t.Fatalf("res = %#v", res)
	}
}

func TestOpApproveRefusesUnmanagedAgent(t *testing.T) { // Review Focus 1
	d, tm, _ := opsDaemon(t, false)
	_, err := d.Handle("approve", args(map[string]string{"sid": "agent1", "expect": "go test ./...", "mode": "single"}))
	if err == nil || !strings.Contains(err.Error(), "not managed") {
		t.Fatalf("err = %v", err)
	}
	if len(tm.sent) != 0 {
		t.Fatalf("keys sent to an unmanaged agent: %v", tm.sent)
	}
}

func TestOpApproveSendsWhenPromptMatches(t *testing.T) {
	d, tm, _ := opsDaemon(t, true)
	res, err := d.Handle("approve", args(map[string]string{"sid": "agent1", "expect": "go test ./...", "mode": "single"}))
	if err != nil {
		t.Fatal(err)
	}
	if r, ok := res.(approve.Result); !ok || !r.Sent || len(tm.sent) != 1 || tm.sent[0][0] != "%1" {
		t.Fatalf("res=%#v sent=%v", res, tm.sent)
	}
}

func TestOpInspectNeverSends(t *testing.T) {
	d, tm, _ := opsDaemon(t, true)
	res, err := d.Handle("inspect", args(map[string]string{"sid": "agent1"}))
	if err != nil {
		t.Fatal(err)
	}
	if in, ok := res.(approve.Inspection); !ok || !in.OK || in.Prompt.Command != "go test ./..." {
		t.Fatalf("res = %#v", res)
	}
	if len(tm.sent) != 0 {
		t.Fatal("inspect sent keys")
	}
}

func TestOpSendKeepsLineBreaksAsBackslashEnter(t *testing.T) {
	d, tm, run := opsDaemon(t, true)
	tm.text = "$ \n"
	if _, err := d.Handle("send", args(map[string]string{"sid": "agent1", "text": "first line\nsecond line\n\nthird"})); err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(run.calls, "\n")
	want := []string{"-l -- first line", "-l -- \\", "Enter", "-l -- second line", "-l -- third"}
	last := -1
	for _, w := range want {
		i := strings.Index(joined[last+1:], w)
		if i < 0 {
			t.Fatalf("missing %q in order:\n%s", w, joined)
		}
		last += i + 1
	}
	if strings.Count(joined, "Enter") != 4 { // three line breaks and the final submit
		t.Fatalf("enters:\n%s", joined)
	}
}

func TestOpSendTypesTextThenEnter(t *testing.T) {
	d, tm, run := opsDaemon(t, true)
	tm.text = "$ \n"
	if _, err := d.Handle("send", args(map[string]string{"sid": "agent1", "text": "use the other branch"})); err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(run.calls, "\n")
	if !strings.Contains(joined, "send-keys -t %1 -l -- use the other branch") || !strings.Contains(joined, "send-keys -t %1 Enter") {
		t.Fatalf("calls:\n%s", joined)
	}
}

func TestOpSendRefusesUnmanagedAndEmptyText(t *testing.T) {
	d, _, run := opsDaemon(t, false)
	if _, err := d.Handle("send", args(map[string]string{"sid": "agent1", "text": "hi"})); err == nil {
		t.Fatal("send to an unmanaged agent must fail")
	}
	d2, _, _ := opsDaemon(t, true)
	if _, err := d2.Handle("send", args(map[string]string{"sid": "agent1", "text": "  "})); err == nil {
		t.Fatal("empty text must fail")
	}
	for _, c := range run.calls {
		if strings.Contains(c, "send-keys") {
			t.Fatalf("keys sent: %s", c)
		}
	}
}

func TestOpUnknownReturnsError(t *testing.T) {
	d, _, _ := opsDaemon(t, true)
	if _, err := d.Handle("nope", nil); err == nil {
		t.Fatal("expected error")
	}
}

func TestOpSendRefusedWhilePermissionPromptIsLive(t *testing.T) { // review I1
	d, _, run := opsDaemon(t, true)
	if _, err := d.Handle("send", args(map[string]string{"sid": "agent1", "text": "2"})); err == nil {
		t.Fatal("typed into a live permission prompt")
	}
	for _, c := range run.calls {
		if strings.Contains(c, "send-keys") {
			t.Fatalf("keys sent: %s", c)
		}
	}
}

func TestOpSendTextStartingWithDashIsNotAFlag(t *testing.T) { // review I2
	d, tm, run := opsDaemon(t, true)
	tm.text = "$ \n"
	d.Handle("send", args(map[string]string{"sid": "agent1", "text": "-t other x"}))
	if !strings.Contains(strings.Join(run.calls, "\n"), "-l -- -t other x") {
		t.Fatalf("calls: %v", run.calls)
	}
}

func TestApproveListShowsWaitingManagedPromptsWithClass(t *testing.T) {
	d, _, _ := opsDaemon(t, true)
	res, err := d.Handle("approve.list", nil)
	if err != nil {
		t.Fatal(err)
	}
	b, _ := json.Marshal(res)
	s := string(b)
	for _, want := range []string{`"items"`, `"sid":"agent1"`, `go test ./...`, `"class":"normal"`, `"bulk_enabled":true`} {
		if !strings.Contains(s, want) {
			t.Fatalf("missing %s in %s", want, s)
		}
	}
}

func TestApproveListSkipsAgentsWithoutALivePromptOrNotManaged(t *testing.T) {
	d, tm, _ := opsDaemon(t, true)
	tm.text = "$ \n"
	if b, _ := json.Marshal(mustHandle(t, d, "approve.list")); !strings.Contains(string(b), `"items":[]`) {
		t.Fatalf("no prompt: %s", b)
	}
	d2, _, _ := opsDaemon(t, false)
	if b, _ := json.Marshal(mustHandle(t, d2, "approve.list")); !strings.Contains(string(b), `"items":[]`) {
		t.Fatalf("unmanaged: %s", b)
	}
}

func mustHandle(t *testing.T, d *Daemon, op string) any {
	t.Helper()
	r, err := d.Handle(op, nil)
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func TestApproveSettingTogglesAndPersistsBulk(t *testing.T) {
	d, _, _ := opsDaemon(t, true)
	d.ApproveSettingsPath = filepath.Join(t.TempDir(), "approve.json")
	if _, err := d.Handle("approve.setting", args(map[string]bool{"bulk": false})); err != nil {
		t.Fatal(err)
	}
	if b, _ := json.Marshal(mustHandle(t, d, "approve.list")); !strings.Contains(string(b), `"bulk_enabled":false`) {
		t.Fatalf("list = %s", b)
	}
	if _, err := d.Approvals.Approve(approveReq("go test ./...", "bulk")); err != nil {
		t.Fatal(err)
	}
	if got, _ := os.ReadFile(d.ApproveSettingsPath); !strings.Contains(string(got), `"bulk":false`) {
		t.Fatalf("not persisted: %s", got)
	}
}

func approveReq(cmd, mode string) approve.Request {
	return approve.Request{Target: "%1", Agent: "x", Project: "/p", ExpectCommand: cmd, Mode: mode}
}

func fakeClaude(t *testing.T, proc, sessions string, pid int, sid string, comm string, rssKB int) {
	pd := filepath.Join(proc, strconv.Itoa(pid))
	os.MkdirAll(pd, 0o755)
	os.WriteFile(filepath.Join(pd, "comm"), []byte(comm+"\n"), 0o644)
	os.WriteFile(filepath.Join(pd, "stat"), []byte(strconv.Itoa(pid)+" ("+comm+") S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 777 0 0\n"), 0o644)
	os.WriteFile(filepath.Join(pd, "status"), []byte("VmRSS:\t"+strconv.Itoa(rssKB)+" kB\n"), 0o644)
	os.MkdirAll(sessions, 0o755)
	os.WriteFile(filepath.Join(sessions, strconv.Itoa(pid)+".json"), []byte(`{"pid":`+strconv.Itoa(pid)+`,"sessionId":"`+sid+`","procStart":"777"}`), 0o644)
}

func liveDaemon(t *testing.T) (*Daemon, string, string, *fakeRun) {
	t.Helper()
	proc, sess := t.TempDir(), t.TempDir()
	run := &fakeRun{}
	d := &Daemon{Store: store.New(t.TempDir(), t.TempDir()), Hours: 12, Cmd: run,
		Panes: &panes.Resolver{ProcRoot: proc, Run: run, SessionsDir: sess, RegistryPath: filepath.Join(t.TempDir(), "p.json")}}
	return d, proc, sess, run
}

func TestAClosedSessionStopsClaimingToWorkOrNeedYou(t *testing.T) {
	d, proc, sess, _ := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "live-1", "claude", 200*1024)
	views := []session.View{
		{SID: "live-1", Agent: "claude", Status: session.Working},
		{SID: "dead-w", Agent: "claude", Status: session.Working},
		{SID: "dead-n", Agent: "claude", Status: session.Waiting, Now: &session.Pending{ID: "t1", Summary: "Bash"}},
		{SID: "dead-d", Agent: "claude", Status: session.Done},
		{SID: "other", Agent: "gemini", Status: session.Waiting},
	}
	d.markLive(views)
	if !views[0].Live || views[0].MemMB != 200 || views[0].Status != session.Working {
		t.Fatalf("live view = %+v", views[0])
	}
	if views[1].Status != session.Done || views[2].Status != session.Done || views[2].Now != nil || views[1].Live {
		t.Fatalf("dead views = %+v %+v", views[1], views[2])
	}
	if views[4].Status != session.Waiting {
		t.Fatal("a non-claude agent was reclassified")
	}
}

func TestRecycledPidOrOtherProcessDoesNotCountAsLive(t *testing.T) {
	d, proc, sess, _ := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "s1", "bash", 1024) // pid now belongs to something else
	fakeClaude(t, proc, sess, 101, "s2", "claude", 1024)
	os.WriteFile(filepath.Join(proc, "101", "stat"), []byte("101 (claude) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 999 0 0\n"), 0o644) // different start time
	views := []session.View{{SID: "s1", Agent: "claude", Status: session.Working}, {SID: "s2", Agent: "claude", Status: session.Working}}
	d.markLive(views)
	if views[0].Live || views[1].Live || views[0].Status != session.Done || views[1].Status != session.Done {
		t.Fatalf("views = %+v", views)
	}
}

func TestNothingIsConcludedWhenThereAreNoSessionFilesAtAll(t *testing.T) {
	d, _, _, _ := liveDaemon(t)
	views := []session.View{{SID: "x", Agent: "claude", Status: session.Working}}
	d.markLive(views)
	if views[0].Status != session.Working {
		t.Fatal("demoted a session although liveness cannot be known")
	}
}

func TestOpInterruptSendsEscape(t *testing.T) {
	d, _, run := opsDaemon(t, true)
	if _, err := d.Handle("interrupt", args(map[string]string{"sid": "agent1"})); err != nil {
		t.Fatal(err)
	}
	if joined := strings.Join(run.calls, "\n"); !strings.Contains(joined, "Escape") {
		t.Fatalf("no Escape sent:\n%s", joined)
	}
}
