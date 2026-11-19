package approve

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

type fakeTmux struct {
	text string
	sent [][]string
	err  error
}

func (f *fakeTmux) Capture(target string) (string, error) { return f.text, f.err }
func (f *fakeTmux) SendKeys(target string, keys ...string) error {
	f.sent = append(f.sent, append([]string{target}, keys...))
	return nil
}

func engine(t *testing.T, tm *fakeTmux, bulk bool) (*Engine, string) {
	t.Helper()
	log := filepath.Join(t.TempDir(), "approvals.jsonl")
	return &Engine{Tmux: tm, LogPath: log, AllowBulk: bulk, Now: func() time.Time { return time.Unix(1_000_000, 0) }}, log
}

func lines(t *testing.T, path string) []string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	return strings.Split(strings.TrimSpace(string(b)), "\n")
}

const rmCmd = "rm -rf data/media/tmp_2026-11-14"

func TestApproveRechecksCommandAndSendsYes(t *testing.T) {
	tm := &fakeTmux{text: bashPrompt}
	e, log := engine(t, tm, true)
	r, err := e.Approve(Request{Target: "sub-claude-x-1", Agent: "claude", Project: "/p", ExpectCommand: rmCmd, Mode: "single"})
	if err != nil || !r.Sent {
		t.Fatalf("r=%+v err=%v", r, err)
	}
	if len(tm.sent) != 1 || tm.sent[0][1] != "1" {
		t.Fatalf("sent = %v", tm.sent)
	}
	if got := lines(t, log); len(got) != 1 || !strings.Contains(got[0], `"mode":"single"`) || !strings.Contains(got[0], "rm -rf") {
		t.Fatalf("log = %v", got)
	}
}

func TestApproveRefusedWhenPromptChanged(t *testing.T) {
	tm := &fakeTmux{text: bashPrompt}
	e, log := engine(t, tm, true)
	r, _ := e.Approve(Request{Target: "t", ExpectCommand: "ls -la", Mode: "single"})
	if r.Sent || len(tm.sent) != 0 || !strings.Contains(r.Reason, "changed") {
		t.Fatalf("r=%+v sent=%v", r, tm.sent)
	}
	if len(lines(t, log)) != 0 {
		t.Fatal("refusal must not be logged as an approval")
	}
}

func TestApproveRefusedWhenNoPrompt(t *testing.T) { // Review Focus 3
	tm := &fakeTmux{text: "$ ls\n"}
	e, _ := engine(t, tm, true)
	if r, _ := e.Approve(Request{Target: "t", ExpectCommand: "x", Mode: "single"}); r.Sent || len(tm.sent) != 0 {
		t.Fatalf("sent keys without a prompt: %+v %v", r, tm.sent)
	}
}

func TestApprovalLoggedAppendOnly(t *testing.T) {
	tm := &fakeTmux{text: strings.ReplaceAll(bashPrompt, rmCmd, "go test ./...")}
	e, log := engine(t, tm, true)
	for i := 0; i < 2; i++ {
		if r, _ := e.Approve(Request{Target: "t", Agent: "claude", Project: "/p", ExpectCommand: "go test ./...", Mode: "single"}); !r.Sent {
			t.Fatalf("approval %d refused: %+v", i, r)
		}
	}
	if got := lines(t, log); len(got) != 2 {
		t.Fatalf("log lines = %d", len(got))
	}
}

func TestBulkDisabledBySetting(t *testing.T) {
	tm := &fakeTmux{text: strings.ReplaceAll(bashPrompt, rmCmd, "go test ./...")}
	e, _ := engine(t, tm, false)
	r, _ := e.Approve(Request{Target: "t", ExpectCommand: "go test ./...", Mode: "bulk"})
	if r.Sent || !strings.Contains(r.Reason, "disabled") {
		t.Fatalf("r = %+v", r)
	}
}

func TestBulkSkipsDestructive(t *testing.T) {
	tm := &fakeTmux{text: bashPrompt}
	e, _ := engine(t, tm, true)
	r, _ := e.Approve(Request{Target: "t", Project: "/p", ExpectCommand: rmCmd, Mode: "bulk"})
	if r.Sent || r.Class != Destructive || len(tm.sent) != 0 {
		t.Fatalf("bulk approved a destructive command: %+v", r)
	}
}

func TestLogFailureBlocksSend(t *testing.T) {
	tm := &fakeTmux{text: strings.ReplaceAll(bashPrompt, rmCmd, "go test ./...")}
	e, _ := engine(t, tm, true)
	blocker := filepath.Join(t.TempDir(), "file")
	os.WriteFile(blocker, []byte("x"), 0o644)
	e.LogPath = filepath.Join(blocker, "a.jsonl") // parent is a regular file: the log cannot be created
	r, err := e.Approve(Request{Target: "t", ExpectCommand: "go test ./...", Mode: "single"})
	if err == nil && r.Sent {
		t.Fatal("sent although the approval could not be logged")
	}
	if len(tm.sent) != 0 {
		t.Fatalf("keys sent: %v", tm.sent)
	}
}

func TestInspectReportsClassWithoutSending(t *testing.T) {
	tm := &fakeTmux{text: bashPrompt}
	e, _ := engine(t, tm, true)
	in, err := e.Inspect("t", "/p")
	if err != nil || !in.OK || in.Class != Destructive || in.Prompt.Command != rmCmd || in.Reason == "" {
		t.Fatalf("in=%+v err=%v", in, err)
	}
	if len(tm.sent) != 0 {
		t.Fatal("inspect must never send keys")
	}
}

func TestCaptureErrorIsReported(t *testing.T) {
	e, _ := engine(t, &fakeTmux{err: errors.New("no such session")}, true)
	if _, err := e.Inspect("t", "/p"); err == nil {
		t.Fatal("expected error")
	}
}

func TestModeMustBeSingleOrBulk(t *testing.T) { // review I3
	tm := &fakeTmux{text: strings.ReplaceAll(bashPrompt, rmCmd, "go test ./...")}
	e, _ := engine(t, tm, true)
	for _, mode := range []string{"", "x", "BULK"} {
		if r, _ := e.Approve(Request{Target: "t", ExpectCommand: "go test ./...", Mode: mode}); r.Sent {
			t.Errorf("mode %q was accepted", mode)
		}
	}
}

func TestEmptyCommandNeverApproves(t *testing.T) {
	tm := &fakeTmux{text: strings.ReplaceAll(bashPrompt, "│   "+rmCmd, "│   ")}
	e, _ := engine(t, tm, true)
	if r, _ := e.Approve(Request{Target: "t", ExpectCommand: "", Mode: "single"}); r.Sent {
		t.Fatal("approved an empty command")
	}
}

type slowTmux struct {
	mu    sync.Mutex
	text  string
	sends int
}

func (s *slowTmux) Capture(string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.text, nil
}

func (s *slowTmux) SendKeys(target string, keys ...string) error {
	time.Sleep(30 * time.Millisecond)
	s.mu.Lock()
	s.sends++
	s.text = "$ \n" // the prompt is gone once answered
	s.mu.Unlock()
	return nil
}

func TestConcurrentApprovalsSendOnce(t *testing.T) { // review I4
	tm := &slowTmux{text: strings.ReplaceAll(bashPrompt, rmCmd, "go test ./...")}
	e := &Engine{Tmux: tm, LogPath: filepath.Join(t.TempDir(), "a.jsonl"), AllowBulk: true, Now: time.Now}
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			e.Approve(Request{Target: "t", ExpectCommand: "go test ./...", Mode: "single"})
		}()
	}
	wg.Wait()
	if tm.sends != 1 {
		t.Fatalf("sends = %d, want 1", tm.sends)
	}
}

func TestTrimLogKeepsTheNewestLinesAndRacesSafelyWithApprovals(t *testing.T) { // review minor
	dir := t.TempDir()
	e := &Engine{LogPath: filepath.Join(dir, "a.jsonl")}
	for i := 0; i < 300; i++ {
		if err := e.appendLog(logLine{Agent: "x", Command: fmt.Sprintf("cmd %d", i)}); err != nil {
			t.Fatal(err)
		}
	}
	var wg sync.WaitGroup
	wg.Add(2)
	go func() {
		defer wg.Done()
		for i := 300; i < 600; i++ {
			e.appendLog(logLine{Agent: "x", Command: fmt.Sprintf("cmd %d", i)})
		}
	}()
	go func() {
		defer wg.Done()
		for i := 0; i < 20; i++ {
			e.TrimLog(1, 50)
		}
	}()
	wg.Wait()
	b, _ := os.ReadFile(e.LogPath)
	lines := strings.Split(strings.TrimSpace(string(b)), "\n")
	if len(lines) == 0 || !strings.Contains(lines[len(lines)-1], "cmd 599") {
		t.Fatalf("the newest approval was lost: last = %q (%d lines)", lines[len(lines)-1], len(lines))
	}
}
