package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"xerm/internal/launcher"
	"xerm/internal/store"
	"xerm/internal/tasks"
)

type fakeStarter struct {
	launched []tasks.Task
	err      error
}

func (f *fakeStarter) Launch(t tasks.Task) (launcher.Result, error) {
	if f.err != nil {
		return launcher.Result{}, f.err
	}
	f.launched = append(f.launched, t)
	return launcher.Result{Tmux: "sub-claude-p-1", SessionID: "sess-" + t.ID}, nil
}

func taskDaemon(t *testing.T, pol tasks.Policy) (*Daemon, *fakeStarter) {
	t.Helper()
	st := &tasks.Store{Path: filepath.Join(t.TempDir(), "tasks.jsonl")}
	fs := &fakeStarter{}
	d := &Daemon{Store: store.New(t.TempDir(), t.TempDir()), Hours: 12, Tasks: st, Starter: fs, TaskPolicy: pol}
	return d, fs
}

func call(t *testing.T, d *Daemon, op string, v any) (json.RawMessage, error) {
	t.Helper()
	b, _ := json.Marshal(v)
	res, err := d.Handle(op, b)
	if err != nil {
		return nil, err
	}
	rb, _ := json.Marshal(res)
	return rb, nil
}

func addQueued(t *testing.T, d *Daemon, title string, deps ...string) tasks.Task {
	t.Helper()
	raw, err := call(t, d, "task.add", map[string]any{"title": title, "prompt": "p", "project": t.TempDir(), "depends_on": deps})
	if err != nil {
		t.Fatal(err)
	}
	var tk tasks.Task
	json.Unmarshal(raw, &tk)
	if _, err := call(t, d, "task.queue", map[string]string{"id": tk.ID}); err != nil {
		t.Fatal(err)
	}
	return tk
}

func TestNothingStartsUntilApproved(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{})
	tk := addQueued(t, d, "a")
	d.Tick(time.Unix(2_000_000, 0), false)
	d.Tick(time.Unix(2_000_100, 0), false)
	if len(fs.launched) != 0 {
		t.Fatalf("started without approval: %v", fs.launched)
	}
	if _, err := call(t, d, "task.approve", map[string]string{"id": tk.ID}); err != nil {
		t.Fatal(err)
	}
	got, _, _ := d.Tasks.Load()
	if len(fs.launched) != 1 || got[0].State != tasks.Running || got[0].SessionID != "sess-"+tk.ID {
		t.Fatalf("launched=%d task=%+v", len(fs.launched), got[0])
	}
}

func TestApproveRefusesDraftAndBlockedDependency(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{})
	raw, _ := call(t, d, "task.add", map[string]any{"title": "d", "prompt": "p", "project": t.TempDir()})
	var draft tasks.Task
	json.Unmarshal(raw, &draft)
	if _, err := call(t, d, "task.approve", map[string]string{"id": draft.ID}); err == nil {
		t.Fatal("approved a draft")
	}
	first := addQueued(t, d, "first")
	second := addQueued(t, d, "second", first.ID)
	if _, err := call(t, d, "task.approve", map[string]string{"id": second.ID}); err == nil {
		t.Fatal("approved a task whose dependency is not done")
	}
	if len(fs.launched) != 0 {
		t.Fatalf("launched = %v", fs.launched)
	}
}

func TestLaunchFailureLeavesTaskQueued(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{})
	fs.err = errors.New("not enough free memory")
	tk := addQueued(t, d, "a")
	if _, err := call(t, d, "task.approve", map[string]string{"id": tk.ID}); err == nil {
		t.Fatal("expected error")
	}
	if got, _, _ := d.Tasks.Load(); got[0].State != tasks.Queued {
		t.Fatalf("state = %s", got[0].State)
	}
}

func TestWithinHoursAutoStartsOnce(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{Mode: "within_hours", StartHour: 0, EndHour: 24, Loc: time.UTC})
	addQueued(t, d, "a")
	d.Tick(time.Unix(2_000_000, 0), false)
	d.Tick(time.Unix(2_000_100, 0), false)
	if len(fs.launched) != 1 {
		t.Fatalf("launched = %d, want 1", len(fs.launched))
	}
}

func TestRunningTaskBecomesDoneWhenSessionDone(t *testing.T) {
	d, _ := taskDaemon(t, tasks.Policy{})
	tk := addQueued(t, d, "a")
	call(t, d, "task.approve", map[string]string{"id": tk.ID})
	drop := t.TempDir()
	os.WriteFile(filepath.Join(drop, "s.json"), []byte(`{"agent":"claude","id":"sess-`+tk.ID+`","cwd":"/p","status":"done","updated":1999999}`), 0o644)
	d.Store = store.New(t.TempDir(), drop)
	d.Tick(time.Unix(2_000_000, 0), false)
	if got, _, _ := d.Tasks.Load(); got[0].State != tasks.Done {
		t.Fatalf("state = %s", got[0].State)
	}
}

func TestTaskListHasCapacityAndCancelWorks(t *testing.T) {
	d, _ := taskDaemon(t, tasks.Policy{})
	d.FreeMB = func() int { return 3000 }
	tk := addQueued(t, d, "a")
	raw, err := call(t, d, "task.list", nil)
	if err != nil {
		t.Fatal(err)
	}
	var out struct {
		Tasks    []tasks.Task `json:"tasks"`
		Capacity int          `json:"capacity"`
	}
	json.Unmarshal(raw, &out)
	if len(out.Tasks) != 1 || out.Capacity < 1 {
		t.Fatalf("out = %+v", out)
	}
	call(t, d, "task.cancel", map[string]string{"id": tk.ID})
	if got, _, _ := d.Tasks.Load(); got[0].State != tasks.Cancelled {
		t.Fatalf("state = %s", got[0].State)
	}
}

type slowStarter struct {
	mu       sync.Mutex
	launches int
}

func (s *slowStarter) Launch(t tasks.Task) (launcher.Result, error) {
	time.Sleep(40 * time.Millisecond)
	s.mu.Lock()
	s.launches++
	s.mu.Unlock()
	return launcher.Result{Tmux: "x", SessionID: "sess-" + t.ID}, nil
}

func TestConcurrentApproveLaunchesOnce(t *testing.T) { // review C4
	d, _ := taskDaemon(t, tasks.Policy{})
	ss := &slowStarter{}
	d.Starter = ss
	tk := addQueued(t, d, "a")
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); d.Handle("task.approve", json.RawMessage(`{"id":"`+tk.ID+`"}`)) }()
	}
	wg.Wait()
	if ss.launches != 1 {
		t.Fatalf("launches = %d, want 1", ss.launches)
	}
}

func TestApproveRefusedOnReadOnlyTaskFile(t *testing.T) { // review I9
	d, fs := taskDaemon(t, tasks.Policy{})
	tk := addQueued(t, d, "a")
	f, _ := os.OpenFile(d.Tasks.Path, os.O_APPEND|os.O_WRONLY, 0o600)
	f.WriteString(`{"v":2,"op":"put","task":{"id":"x","title":"new","state":"draft"}}` + "\n")
	f.Close()
	if _, err := call(t, d, "task.approve", map[string]string{"id": tk.ID}); err == nil {
		t.Fatal("approved while the task file is read-only")
	}
	if len(fs.launched) != 0 {
		t.Fatal("launched an agent that could not be recorded")
	}
}

func TestOneFailingTaskDoesNotBlockTheQueue(t *testing.T) { // review I8
	d, _ := taskDaemon(t, tasks.Policy{Mode: "within_hours", StartHour: 0, EndHour: 24, Loc: time.UTC})
	d.Starter = &failFirst{}
	addQueued(t, d, "bad")
	addQueued(t, d, "good")
	d.Tick(time.Unix(2_000_000, 0), false)
	got, _, _ := d.Tasks.Load()
	if got[1].State != tasks.Running {
		t.Fatalf("second task state = %s: the failing first task blocked it", got[1].State)
	}
	d.Tick(time.Unix(2_000_003, 0), false)
	if f := d.Starter.(*failFirst); f.badTries != 1 {
		t.Fatalf("failing task retried %d times within the back-off", f.badTries)
	}
}

type failFirst struct{ badTries int }

func (f *failFirst) Launch(t tasks.Task) (launcher.Result, error) {
	if t.Title == "bad" {
		f.badTries++
		return launcher.Result{}, errors.New("project directory missing")
	}
	return launcher.Result{Tmux: "x", SessionID: "s-" + t.ID}, nil
}

func TestReservedMBCoversRecentStarts(t *testing.T) { // review I5
	d, _ := taskDaemon(t, tasks.Policy{})
	tk := addQueued(t, d, "a")
	call(t, d, "task.approve", map[string]string{"id": tk.ID})
	if got := d.ReservedMB(time.Now()); got != tasks.DefaultAgentMB {
		t.Fatalf("reserved = %d", got)
	}
	if got := d.ReservedMB(time.Now().Add(5 * time.Minute)); got != 0 {
		t.Fatalf("reserved after 5 min = %d", got)
	}
}

func TestAgentStartLaunchesInteractiveWithoutATask(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{})
	res, err := d.Handle("agent.start", json.RawMessage(`{"project":"`+t.TempDir()+`"}`))
	if err != nil {
		t.Fatal(err)
	}
	m := res.(map[string]string)
	if len(fs.launched) != 1 || fs.launched[0].Prompt != "" || m["tmux"] == "" || m["sid"] == "" {
		t.Fatalf("launched=%v res=%v", fs.launched, m)
	}
	if list, _, _ := d.Tasks.Load(); len(list) != 0 {
		t.Fatal("interactive start must not create a task")
	}
	if _, err := d.Handle("agent.start", json.RawMessage(`{"project":"relative/dir"}`)); err == nil {
		t.Fatal("accepted a relative project path")
	}
}

func TestCancelRunningTaskStopsItsAgent(t *testing.T) { // review I10
	d, _ := taskDaemon(t, tasks.Policy{})
	run := &fakeRun{}
	d.Cmd = run
	tk := addQueued(t, d, "a")
	call(t, d, "task.approve", map[string]string{"id": tk.ID})
	if _, err := call(t, d, "task.cancel", map[string]string{"id": tk.ID}); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(strings.Join(run.calls, "\n"), "kill-session -t =sub-claude-p-1") {
		t.Fatalf("agent not stopped: %v", run.calls)
	}
}

func TestDaemonSpawnsDueRecurringTasksButNeverRunsTheTemplate(t *testing.T) {
	d, fs := taskDaemon(t, tasks.Policy{})
	raw, err := call(t, d, "task.add", map[string]any{"title": "Nightly", "prompt": "p", "project": t.TempDir(), "schedule": "every 1h"})
	if err != nil {
		t.Fatal(err)
	}
	var tpl tasks.Task
	json.Unmarshal(raw, &tpl)
	d.Tick(time.Unix(tpl.NextRun, 0).Add(time.Minute), false)
	list, _, _ := d.Tasks.Load()
	queued := 0
	for _, x := range list {
		if x.State == tasks.Queued {
			queued++
		}
	}
	if queued != 1 || len(fs.launched) != 0 {
		t.Fatalf("queued=%d launched=%d: a due run is queued for approval, never auto-started", queued, len(fs.launched))
	}
	if _, err := call(t, d, "task.approve", map[string]string{"id": tpl.ID}); err == nil {
		t.Fatal("a recurring template must not be startable itself")
	}
}

func TestAgentsMayClaimQueuedTasksOnlyUnderTheWithinHoursPolicy(t *testing.T) { // review: claim must not bypass approval
	d, fs := taskDaemon(t, tasks.Policy{Mode: "ask"})
	tk := addQueued(t, d, "job")
	if _, err := call(t, d, "task.claim", map[string]string{"id": tk.ID, "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}); err == nil || !strings.Contains(err.Error(), "approval") {
		t.Fatalf("claim under ask policy: %v", err)
	}
	if len(fs.launched) != 0 {
		t.Fatal("claiming launched an agent")
	}
	d.TaskPolicy = tasks.Policy{Mode: "within_hours", StartHour: 0, EndHour: 24}
	raw, err := call(t, d, "task.claim", map[string]string{"id": tk.ID, "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"})
	if err != nil {
		t.Fatal(err)
	}
	var got tasks.Task
	json.Unmarshal(raw, &got)
	if got.State != tasks.Running || got.SessionID != "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee" || len(fs.launched) != 0 {
		t.Fatalf("got=%+v launched=%d", got, len(fs.launched))
	}
	if _, err := call(t, d, "task.claim", map[string]string{"id": tk.ID}); err == nil {
		t.Fatal("a running task was claimed twice")
	}
	if _, err := call(t, d, "task.progress", map[string]any{"id": tk.ID, "note": "halfway"}); err != nil {
		t.Fatal(err)
	}
}

func TestClaimRejectsAForgedSessionId(t *testing.T) {
	d, _ := taskDaemon(t, tasks.Policy{Mode: "within_hours", StartHour: 0, EndHour: 24})
	tk := addQueued(t, d, "job")
	if _, err := call(t, d, "task.claim", map[string]string{"id": tk.ID, "session_id": "../../etc/passwd"}); err == nil {
		t.Fatal("accepted a malformed session id")
	}
}

func TestRecurringTemplatesCannotBeClaimedAndProgressChecksTheSession(t *testing.T) {
	d, _ := taskDaemon(t, tasks.Policy{Mode: "within_hours", StartHour: 0, EndHour: 24})
	tk := addQueued(t, d, "job")
	if _, err := call(t, d, "task.claim", map[string]string{"id": tk.ID, "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}); err != nil {
		t.Fatal(err)
	}
	if _, err := call(t, d, "task.progress", map[string]any{"id": tk.ID, "note": "x", "session_id": "bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee"}); err == nil {
		t.Fatal("another session reported on the task")
	}
	if _, err := call(t, d, "task.progress", map[string]any{"id": tk.ID, "note": "x", "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}); err != nil {
		t.Fatal(err)
	}
}
