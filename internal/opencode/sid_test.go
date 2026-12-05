package opencode

import (
	"os/exec"
	"path/filepath"
	"testing"
)

func TestThreadRejectsBadSessionIDs(t *testing.T) {
	r := &Reader{DB: "/nonexistent.db"}
	for _, sid := range []string{"", "a b", "x;rm", "../x", "'; drop"} {
		if _, err := r.Thread(sid, 5); err == nil || err.Error() != "bad session id" {
			t.Errorf("sid %q: got %v", sid, err)
		}
	}
}

func TestThreadReadsMessagesWithIDAndCountOnStdin(t *testing.T) {
	db := filepath.Join(t.TempDir(), "o.db")
	setup := `import sqlite3,sys,json
c=sqlite3.connect(sys.argv[1])
c.execute("create table session_message(session_id text, type text, data text, time_created integer, seq integer)")
rows=[("s1","user",json.dumps({"text":"hello"}),1,1),("s1","assistant",json.dumps({"content":[{"type":"text","text":"hi there"}]}),2,2),("s2","user",json.dumps({"text":"other"}),3,3)]
c.executemany("insert into session_message values (?,?,?,?,?)",rows);c.commit()`
	if out, err := exec.Command("python3", "-c", setup, db).CombinedOutput(); err != nil {
		t.Skipf("no python3 sqlite: %v %s", err, out)
	}
	turns, err := (&Reader{DB: db}).Thread("s1", 5)
	if err != nil || len(turns) != 2 || turns[0].Text != "hello" || turns[1].Text != "hi there" {
		t.Fatalf("got %+v, %v", turns, err)
	}
}
