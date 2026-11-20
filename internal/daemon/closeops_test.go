package daemon

import (
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"
	"xerm/internal/store"

	"xerm/internal/session"
	"xerm/internal/tasks"
)

// closeDaemon: one live claude (pid 100) in tmux pane %7 of session sub-x-1, status given.
func closeDaemon(t *testing.T, status session.Status, ageSec int) (*Daemon, *fakeRun) {
	d, proc, sess, run := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "sid-1", "claude", 300*1024)
	run.list = "sub-x-1|%7|100\n"
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{"panes":[{"tmux":"sub-x-1","sid":"sid-1"}]}`), 0o644)
	d.Panes.RegistryPath = reg
	d.ReapPath = filepath.Join(t.TempDir(), "reap.json")
	d.reply.Sessions = []session.View{{SID: "sid-1", Agent: "claude", Project: "p", CWD: "/p", Status: status, AgeSec: ageSec, Live: true, MemMB: 300}}
	return d, run
}

func killed(run *fakeRun) bool {
	for _, c := range run.calls {
		if strings.HasPrefix(c, "tmux kill-pane") {
			return strings.Contains(c, "-t %7")
		}
	}
	return false
}

func TestCloseKillsThePaneOfAnIdleSession(t *testing.T) {
	d, run := closeDaemon(t, session.Done, 600)
	if _, err := call(t, d, "session.close", map[string]any{"sid": "sid-1"}); err != nil {
		t.Fatal(err)
	}
	if !killed(run) {
		t.Fatalf("calls = %v", run.calls)
	}
}

func TestClosingAWorkingSessionNeedsForce(t *testing.T) {
	d, run := closeDaemon(t, session.Working, 5)
	if _, err := call(t, d, "session.close", map[string]any{"sid": "sid-1"}); err == nil || !strings.Contains(err.Error(), "working") {
		t.Fatalf("err = %v", err)
	}
	if killed(run) {
		t.Fatal("killed a working session without force")
	}
	if _, err := call(t, d, "session.close", map[string]any{"sid": "sid-1", "force": true}); err != nil || !killed(run) {
		t.Fatalf("err=%v calls=%v", err, run.calls)
	}
}

func TestCloseRefusesEndedAndUnknownSessions(t *testing.T) {
	d, _ := closeDaemon(t, session.Done, 600)
	d.reply.Sessions[0].Live = false
	if _, err := call(t, d, "session.close", map[string]any{"sid": "sid-1"}); err == nil {
		t.Fatal("closed a session that is not running")
	}
	if _, err := call(t, d, "session.close", map[string]any{"sid": "nope"}); err == nil {
		t.Fatal("closed an unknown session")
	}
}

func TestCloseTerminatesAnUnmanagedClaudeProcess(t *testing.T) {
	d, proc, sess, _ := liveDaemon(t)
	_ = proc
	dir := t.TempDir()
	sleep, _ := exec.LookPath("sleep")
	claude := filepath.Join(dir, "claude")
	os.Symlink(sleep, claude)
	c := exec.Command(claude, "60")
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	defer c.Process.Kill()
	go c.Wait()
	d.Panes.ProcRoot = "/proc"
	os.MkdirAll(sess, 0o755)
	pid := c.Process.Pid
	os.WriteFile(filepath.Join(sess, strconv.Itoa(pid)+".json"), []byte(`{"pid":`+strconv.Itoa(pid)+`,"sessionId":"sid-9","procStart":"`+procStart("/proc/"+strconv.Itoa(pid))+`"}`), 0o644)
	d.reply.Sessions = []session.View{{SID: "sid-9", Agent: "claude", Status: session.Done, Live: true}}
	if _, err := call(t, d, "session.close", map[string]any{"sid": "sid-9"}); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if err := syscall.Kill(pid, 0); err != nil || procState(pid) == "Z" {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("the claude process is still running")
}

func procState(pid int) string {
	b, _ := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	s := string(b)
	if i := strings.LastIndex(s, ")"); i >= 0 && len(s) > i+2 {
		return s[i+2 : i+3]
	}
	return ""
}

func TestIdleListHasOnlyManagedUnattachedFinishedSessionsWithMemory(t *testing.T) {
	d, _ := closeDaemon(t, session.Done, 600)
	raw, err := call(t, d, "session.idle", nil)
	if err != nil || !strings.Contains(string(raw), `"sid-1"`) || !strings.Contains(string(raw), `"mem_mb":300`) {
		t.Fatalf("raw=%s err=%v", raw, err)
	}
	d.reply.Sessions[0].Status = session.Working
	if raw, _ := call(t, d, "session.idle", nil); strings.Contains(string(raw), "sid-1") {
		t.Fatal("a working session is listed as idle")
	}
	d.reply.Sessions[0].Status = session.Waiting
	if raw, _ := call(t, d, "session.idle", nil); strings.Contains(string(raw), "sid-1") {
		t.Fatal("a session that needs you is listed as idle")
	}
}

func TestAttachedSessionsAreNotIdle(t *testing.T) {
	d, run := closeDaemon(t, session.Done, 600)
	run.attached = "1"
	if raw, _ := call(t, d, "session.idle", nil); strings.Contains(string(raw), "sid-1") {
		t.Fatalf("a session someone is looking at was listed: %s", raw)
	}
}

func TestReaperClosesOnlyAfterTheConfiguredIdleTimeAndNeverRunningTasks(t *testing.T) {
	d, run := closeDaemon(t, session.Done, 59*60)
	call(t, d, "reap.setting", map[string]any{"idle_minutes": 60})
	d.reapTick(time.Now(), d.views())
	if killed(run) {
		t.Fatal("closed a session that has been idle less than the limit")
	}
	d.reply.Sessions[0].AgeSec = 61 * 60
	d.Tasks = &tasks.Store{Path: filepath.Join(t.TempDir(), "t.jsonl")}
	tk, _ := d.Tasks.Add(tasks.Task{Title: "x", Prompt: "p", Project: t.TempDir()})
	d.Tasks.SetState(tk.ID, tasks.Queued)
	d.Tasks.Start(tk.ID, "sid-1", "")
	d.lastReap = time.Time{}
	d.reapTick(time.Now(), d.views())
	if killed(run) {
		t.Fatal("closed the session of a running task")
	}
	d.Tasks.SetState(tk.ID, tasks.Done)
	d.lastReap = time.Time{}
	d.reapTick(time.Now(), d.views())
	if !killed(run) {
		t.Fatalf("an idle session past the limit was not closed: %v", run.calls)
	}
	if b, _ := os.ReadFile(filepath.Join(filepath.Dir(d.ReapPath), "reaped.jsonl")); !strings.Contains(string(b), "sid-1") {
		t.Fatal("the closure was not logged")
	}
}

func TestReaperOffWhenZeroAndSettingIsValidated(t *testing.T) {
	d, run := closeDaemon(t, session.Done, 99999)
	call(t, d, "reap.setting", map[string]any{"idle_minutes": 0})
	d.reapTick(time.Now(), d.views())
	if killed(run) {
		t.Fatal("reaper ran while switched off")
	}
	if _, err := call(t, d, "reap.setting", map[string]any{"idle_minutes": 2}); err == nil {
		t.Fatal("a 2 minute limit was accepted")
	}
	raw, _ := call(t, d, "reap.setting", nil)
	if !strings.Contains(string(raw), `"idle_minutes":0`) {
		t.Fatalf("raw = %s", raw)
	}
}

func TestReaperDefaultIsTwoHours(t *testing.T) {
	d, _ := closeDaemon(t, session.Done, 1)
	raw, _ := call(t, d, "reap.setting", nil)
	if !strings.Contains(string(raw), `"idle_minutes":120`) {
		t.Fatalf("raw = %s", raw)
	}
}

func TestRunningClaudeWithoutATranscriptIsOnTheBoardAndClosable(t *testing.T) {
	d, proc, sess, run := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "fresh-sid", "claude", 210*1024)
	os.WriteFile(filepath.Join(sess, "100.json"), []byte(`{"pid":100,"sessionId":"fresh-sid","procStart":"777","cwd":"/work/certin","startedAt":1000000,"updatedAt":1060000,"status":"idle"}`), 0o644)
	run.list = "sub-claude-certin-1|%6|100\n"
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{"panes":[{"tmux":"sub-claude-certin-1","sid":"fresh-sid"}]}`), 0o644)
	d.Panes.RegistryPath = reg
	d.ReapPath = filepath.Join(t.TempDir(), "reap.json")
	views := d.addUnseen(nil, time.Unix(1000+3*3600, 0))
	if len(views) != 1 || views[0].SID != "fresh-sid" || views[0].Project != "certin" || !views[0].Live || views[0].MemMB != 210 || views[0].Status != session.Idle || views[0].AgeSec < 10000 {
		t.Fatalf("views = %+v", views)
	}
	d.reply.Sessions = views
	if _, err := call(t, d, "session.close", map[string]any{"sid": "fresh-sid"}); err != nil || !killed2(run, "%6") {
		t.Fatalf("err=%v calls=%v", err, run.calls)
	}
}

func TestAnOrphanPaneIsListedAndClosedByPaneId(t *testing.T) {
	d, proc, _, run := liveDaemon(t)
	_ = proc
	fakeProcTree(t, d.Panes.ProcRoot, 78850, "/work/xerm")
	run.list = "sub-claude-xerm-1|%0|78850\n"
	d.ReapPath = filepath.Join(t.TempDir(), "reap.json")
	views := d.addUnseen(nil, time.Now())
	if len(views) != 1 || views[0].SID != "pane:%0" || views[0].Project != "xerm" || !views[0].Live {
		t.Fatalf("views = %+v", views)
	}
	d.reply.Sessions = views
	if _, err := call(t, d, "session.close", map[string]any{"sid": "pane:%0"}); err != nil || !killed2(run, "%0") {
		t.Fatalf("err=%v calls=%v", err, run.calls)
	}
	if _, err := call(t, d, "session.close", map[string]any{"sid": "pane:%99"}); err == nil {
		t.Fatal("closed a pane that holds no claude")
	}
	raw, _ := call(t, d, "session.idle", nil)
	if !strings.Contains(string(raw), "pane:%0") {
		t.Fatalf("orphan not in the idle list: %s", raw)
	}
}

func killed2(run *fakeRun, pane string) bool {
	for _, c := range run.calls {
		if c == "tmux kill-pane -t "+pane {
			return true
		}
	}
	return false
}

func fakeProcTree(t *testing.T, root string, pid int, cwd string) {
	d := filepath.Join(root, strconv.Itoa(pid))
	os.MkdirAll(filepath.Join(d, "task", strconv.Itoa(pid)), 0o755)
	os.WriteFile(filepath.Join(d, "comm"), []byte("claude\n"), 0o644)
	os.WriteFile(filepath.Join(d, "cmdline"), []byte("claude\x00"), 0o644)
	os.WriteFile(filepath.Join(d, "status"), []byte("VmRSS:\t81920 kB\n"), 0o644)
	os.MkdirAll(cwd, 0o755)
	os.Symlink(cwd, filepath.Join(d, "cwd"))
}

// subagentFixture: a live session whose transcript sits in a root, with sub-agent files next to it.
func subagentFixture(t *testing.T) (*Daemon, string, []session.View) {
	d, proc, sess, _ := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "sid-sub", "claude", 1024)
	root := t.TempDir()
	proj := filepath.Join(root, "-p")
	os.MkdirAll(filepath.Join(proj, "sid-sub", "subagents"), 0o755)
	os.WriteFile(filepath.Join(proj, "sid-sub.jsonl"), []byte("{}\n"), 0o644)
	d.Store.SetRoots([]store.Root{{Path: root, Account: "Default", ID: "default"}})
	return d, filepath.Join(proj, "sid-sub", "subagents"), []session.View{{SID: "sid-sub", Agent: "claude", Status: session.Done}}
}

func subagent(t *testing.T, dir, id, meta string, age time.Duration) {
	os.WriteFile(filepath.Join(dir, "agent-"+id+".meta.json"), []byte(meta), 0o644)
	p := filepath.Join(dir, "agent-"+id+".jsonl")
	os.WriteFile(p, []byte("{}\n"), 0o644)
	old := time.Now().Add(-age)
	os.Chtimes(p, old, old)
}

func TestARunningSubagentMakesTheSessionWorkingNotDone(t *testing.T) {
	d, dir, views := subagentFixture(t)
	subagent(t, dir, "a1", `{"agentType":"general-purpose","description":"review"}`, 20*time.Second)
	subagent(t, dir, "a2", `{"agentType":"general-purpose"}`, time.Minute)
	subagent(t, dir, "done", `{"finished":true}`, time.Second)                // finished: not counted
	subagent(t, dir, "stale", `{"agentType":"general-purpose"}`, 3*time.Hour) // abandoned long ago: not counted
	d.markLive(views)
	v := views[0]
	if v.Subagents != 2 || v.Status != session.Working || !v.Live {
		t.Fatalf("view = %+v", v)
	}
}

func TestNoRunningSubagentsLeavesTheSessionAsItWas(t *testing.T) {
	d, dir, views := subagentFixture(t)
	subagent(t, dir, "done", `{"finished":true}`, time.Second)
	d.markLive(views)
	if views[0].Subagents != 0 || views[0].Status != session.Done {
		t.Fatalf("view = %+v", views[0])
	}
}

func TestASessionWithRunningSubagentsIsNeverOfferedForClosingAndNeedsForce(t *testing.T) {
	d, dir, views := subagentFixture(t)
	subagent(t, dir, "a1", `{}`, time.Second)
	d.markLive(views)
	d.reply.Sessions = views
	reg := filepath.Join(t.TempDir(), "panes.json")
	os.WriteFile(reg, []byte(`{"panes":[{"tmux":"sub-x-1","sid":"sid-sub"}]}`), 0o644)
	d.Panes.RegistryPath = reg
	if got := d.idleCandidates(views, 0); len(got) != 0 {
		t.Fatalf("a session with working sub-agents is an idle candidate: %+v", got)
	}
	if _, err := d.closeSession("sid-sub", false, "idle"); err == nil || !strings.Contains(err.Error(), "background agent") {
		t.Fatalf("err = %v", err)
	}
}

func TestAWaitingSessionKeepsNeedingYouEvenWithSubagents(t *testing.T) {
	d, dir, views := subagentFixture(t)
	views[0].Status = session.Waiting
	subagent(t, dir, "a1", `{}`, time.Second)
	d.markLive(views)
	if views[0].Status != session.Waiting || views[0].Subagents != 1 {
		t.Fatalf("view = %+v", views[0])
	}
}

func TestAResumedSessionShowsTheFolderItIsRunningInNow(t *testing.T) {
	d, proc, sess, _ := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "sid-r", "claude", 1024)
	os.WriteFile(filepath.Join(sess, "100.json"), []byte(`{"pid":100,"sessionId":"sid-r","procStart":"777","cwd":"/work/xerm"}`), 0o644)
	views := []session.View{{SID: "sid-r", Agent: "claude", Project: "testys", CWD: "/home/testys", Status: session.Working}}
	d.markLive(views)
	if views[0].CWD != "/work/xerm" || views[0].Project != "xerm" || !views[0].Live {
		t.Fatalf("view = %+v", views[0])
	}
}
