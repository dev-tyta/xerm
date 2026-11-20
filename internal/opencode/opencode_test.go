package opencode

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

func fixtureDB(t *testing.T) string {
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("no python3")
	}
	p := filepath.Join(t.TempDir(), "opencode.db")
	py := `
import sqlite3, sys, json
c = sqlite3.connect(sys.argv[1])
c.execute("create table session_v2 (id text, project_id text, parent_id text, directory text, title text, model text, cost real, tokens_input int, tokens_output int, time_created int, time_updated int, time_busy int, time_idle int, time_archived int)")
c.execute("create table session_message (id text, session_id text, type text, seq int, data text)")
now = int(sys.argv[2])
rows = [("ses_busy", "/p/busy", "Fix login", now-5000, now-1000, now-2000, now-9000), ("ses_done", "/p/done", "", now-90000, now-60000, now-65000, now-60000),
        ("ses_old", "/p/old", "Old", now-99999999, now-99999999, 0, 0)]
for sid, d, title, cr, up, busy, idle in rows:
    c.execute("insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (sid, "pr", None, d, title, json.dumps({"id": "deepseek-v4.1-flash-free", "providerID": "opencode"}), 0.0, 10, 5, cr, up, busy, idle, None))
    c.execute("insert into session_message values (?,?,?,?,?)", (sid+"u", sid, "user", 1, json.dumps({"text": "please do the thing\nsecond line"})))
    c.execute("insert into session_message values (?,?,?,?,?)", (sid+"a", sid, "assistant", 2, json.dumps({"content": [{"type": "reasoning", "text": "hm"}, {"type": "text", "text": "Done: it works."}]})))
c.execute("insert into session_v2 values ('ses_child','pr','ses_busy','/p/busy','sub',null,0,0,0,?,?,0,0,null)", (now, now))
c.commit()
`
	now := time.Now().UnixMilli()
	if out, err := exec.Command("python3", "-c", py, p, itoa(now)).CombinedOutput(); err != nil {
		t.Fatalf("fixture: %v %s", err, out)
	}
	return p
}

func TestSessionsBecomeBoardViewsWithStatus(t *testing.T) {
	r := &Reader{DB: fixtureDB(t)}
	vs := r.Views(time.Now())
	by := map[string]int{}
	for i, v := range vs {
		by[v.SID] = i
	}
	if len(vs) != 2 || vs[by["ses_busy"]].Status != "working" || vs[by["ses_done"]].Status != "done" {
		t.Fatalf("views = %+v", vs)
	}
	b := vs[by["ses_busy"]]
	if b.Agent != "opencode" || b.Project != "busy" || b.CWD != "/p/busy" || b.Title != "Fix login" || b.Text != "Done: it works." || b.Prompt == "" || b.Method.Model != "deepseek-v4.1-flash-free" {
		t.Fatalf("busy = %+v", b)
	}
	if d := vs[by["ses_done"]]; d.Title != "please do the thing" || d.AgeSec < 55 {
		t.Fatalf("done = %+v", d)
	}
}

func TestMissingDatabaseOrBrokenFileGivesNothing(t *testing.T) {
	if vs := (&Reader{DB: filepath.Join(t.TempDir(), "none.db")}).Views(time.Now()); len(vs) != 0 {
		t.Fatalf("views = %v", vs)
	}
	bad := filepath.Join(t.TempDir(), "bad.db")
	os.WriteFile(bad, []byte("not sqlite"), 0o600)
	if vs := (&Reader{DB: bad}).Views(time.Now()); len(vs) != 0 {
		t.Fatalf("views = %v", vs)
	}
}
