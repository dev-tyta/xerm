package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/session"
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
