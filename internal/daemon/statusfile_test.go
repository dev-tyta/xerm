package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/session"
	"xerm/internal/sysmon"
	"xerm/internal/usage"
)

func TestTopBarKeepsOnlyWhatNeedsAttentionAndTheAccountLimit(t *testing.T) {
	rep := ipc.Reply{TS: 5, Counts: ipc.Counts{Working: 2, Waiting: 1, Done: 6}, Sessions: []session.View{
		{SID: "d", Project: "done", Status: session.Done},
		{SID: "w", Project: "work", Status: session.Working, Subagents: 2},
		{SID: "n", Project: "ask", Status: session.Waiting, Now: &session.Pending{Summary: "Bash: rm x"}},
		{SID: "i", Project: "idle", Status: session.Idle},
	}, AccountUsage: map[string]*usage.Summary{"Personal": {Known: true, FiveHourPct: 16, FiveHourResetsIn: 3000}}}
	tb := topBar(rep, "Personal")
	if len(tb.Sessions) != 2 || tb.Sessions[0].SID != "n" || tb.Sessions[0].Doing != "Bash: rm x" || tb.Sessions[1].SID != "w" || tb.Sessions[1].Subagents != 2 {
		t.Fatalf("sessions = %+v", tb.Sessions)
	}
	if tb.Account == nil || tb.Account.Name != "Personal" || tb.Account.Pct != 16 || tb.Account.ResetsIn != 3000 {
		t.Fatalf("account = %+v", tb.Account)
	}
	if tb.Counts.Waiting != 1 {
		t.Fatalf("counts = %+v", tb.Counts)
	}
}

func TestStatusFileIsWrittenOnChangeAndRefreshedEveryTenSeconds(t *testing.T) {
	d := &Daemon{StatusPath: filepath.Join(t.TempDir(), "run", "xerm-status.json")}
	rep := ipc.Reply{TS: 1, Counts: ipc.Counts{Waiting: 1}}
	t0 := time.Unix(1000, 0)
	d.writeStatusFile(rep, t0)
	read := func() TopBar {
		b, err := os.ReadFile(d.StatusPath)
		if err != nil {
			t.Fatal(err)
		}
		var tb TopBar
		if json.Unmarshal(b, &tb) != nil {
			t.Fatalf("bad file %s", b)
		}
		return tb
	}
	if tb := read(); tb.TS != 1 || tb.Counts.Waiting != 1 {
		t.Fatalf("tb = %+v", tb)
	}
	rep.TS = 2
	d.writeStatusFile(rep, t0.Add(3*time.Second)) // nothing changed, 3 s: not rewritten
	if read().TS != 1 {
		t.Fatal("rewritten although nothing changed")
	}
	d.writeStatusFile(rep, t0.Add(11*time.Second)) // heartbeat
	if read().TS != 2 {
		t.Fatal("no heartbeat rewrite")
	}
	rep.Counts.Waiting = 0
	rep.TS = 3
	d.writeStatusFile(rep, t0.Add(12*time.Second)) // changed
	if tb := read(); tb.Counts.Waiting != 0 || tb.TS != 3 {
		t.Fatalf("change not written: %+v", tb)
	}
	if fi, _ := os.Stat(d.StatusPath); fi.Mode().Perm() != 0o600 {
		t.Fatalf("mode = %v", fi.Mode())
	}
}

func TestNotificationChoiceIsSavedAndDefaultsToBothOn(t *testing.T) {
	t.Setenv("XERM_NOTIFY", "") // the machine\'s own setting must not leak into the test
	d := &Daemon{NotifyPath: filepath.Join(t.TempDir(), "n.json")}
	if c := d.NotifyConfig(); !c.NeedsYou || !c.Done {
		t.Fatalf("default = %+v", c)
	}
	off := false
	if _, err := d.notifyOp(json.RawMessage(`{"done":false}`)); err != nil {
		t.Fatal(err)
	}
	_ = off
	if c := d.NotifyConfig(); !c.NeedsYou || c.Done {
		t.Fatalf("after = %+v", c)
	}
	t.Setenv("XERM_NOTIFY", "0")
	if c := d.NotifyConfig(); !c.NeedsYou { // a saved choice wins over the old switch
		t.Fatalf("env overrode the saved choice: %+v", c)
	}
	d2 := &Daemon{NotifyPath: filepath.Join(t.TempDir(), "none.json")}
	if c := d2.NotifyConfig(); c.NeedsYou || c.Done {
		t.Fatalf("XERM_NOTIFY=0 ignored: %+v", c)
	}
}

func TestTopBarListsEveryLiveSessionWithItsState(t *testing.T) {
	rep := ipc.Reply{Counts: ipc.Counts{Done: 2}, Sessions: []session.View{
		{SID: "a", Project: "a", Status: session.Done, Live: true, AgeSec: 300},
		{SID: "b", Project: "b", Status: session.Done, Live: false},
		{SID: "c", Project: "c", Status: session.Working, Live: true},
		{SID: "d", Project: "d", Status: session.Idle, Live: true, AgeSec: 7200},
	}}
	tb := topBar(rep, "")
	var got []string
	for _, s := range tb.Sessions {
		got = append(got, s.SID+":"+s.Status)
	}
	if len(got) != 3 || got[0] != "c:working" || got[1] != "a:done" || got[2] != "d:idle" || tb.Sessions[1].AgeSec != 300 {
		t.Fatalf("sessions = %v %+v", got, tb.Sessions)
	}
}

func TestSecondByCountdownsDoNotCountAsChanges(t *testing.T) {
	d, proc, sess, _ := liveDaemon(t)
	fakeClaude(t, proc, sess, 100, "sid-1", "claude", 1024)
	t0 := time.Unix(2_000_000, 0)
	d.Tick(t0, false)
	v := d.ver
	d.Tick(t0.Add(time.Second), false) // only the clock moved
	if d.ver != v {
		t.Fatalf("version bumped by a second passing: %d -> %d", v, d.ver)
	}
}

func TestSysFileIsWrittenForThePanelRAMApplet(t *testing.T) {
	d := &Daemon{SysPath: filepath.Join(t.TempDir(), "sys.json")}
	d.writeSysFile(&sysmon.Snapshot{TS: 5, CPUPct: 12, Mem: sysmon.Mem{UsedMB: 4000, TotalMB: 7800}})
	b, err := os.ReadFile(d.SysPath)
	if err != nil || !strings.Contains(string(b), `"used_mb":4000`) || !strings.Contains(string(b), `"top_mem"`) {
		t.Fatalf("b=%s err=%v", b, err)
	}
}

func TestSysFileCarriesAnHourOfHistoryForTheGraph(t *testing.T) {
	d := &Daemon{SysPath: filepath.Join(t.TempDir(), "sys.json")}
	for i := 0; i < sysHistory+20; i++ {
		d.writeSysFile(&sysmon.Snapshot{CPUPct: i % 100, Mem: sysmon.Mem{Pct: 50 + i%10}})
	}
	var got struct {
		History map[string][]int `json:"history"`
		CPUPct  int              `json:"cpu_pct"`
	}
	b, _ := os.ReadFile(d.SysPath)
	if json.Unmarshal(b, &got) != nil || len(got.History["mem"]) != sysHistory || len(got.History["cpu"]) != sysHistory {
		t.Fatalf("history = %v", got.History)
	}
	if h := got.History["cpu"]; h[len(h)-1] != (sysHistory+19)%100 || got.CPUPct == 0 && false {
		t.Fatalf("newest point not last: %v", h[len(h)-3:])
	}
}
