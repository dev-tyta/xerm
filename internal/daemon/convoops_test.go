package daemon

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xerm/internal/convo"
)

func TestConvoGetAndSearchOps(t *testing.T) {
	d, _, home := accountDaemon(t)
	d.refreshAccountRoots()
	sid := "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
	p := seedSession(t, filepath.Join(home, ".claude", "projects"), "Default", sid)
	os.WriteFile(p, []byte(`{"type":"user","timestamp":"`+time.Now().Add(-time.Minute).UTC().Format(time.RFC3339)+`","cwd":"/home/u/p","message":{"role":"user","content":"fix the upload timeout"}}`+"\n"), 0o600)
	res, err := d.Handle("convo.get", json.RawMessage(`{"sid":"`+sid+`"}`))
	if err != nil {
		t.Fatal(err)
	}
	th := res.(convo.Thread)
	if len(th.Turns) != 1 || th.Turns[0].Text != "fix the upload timeout" {
		t.Fatalf("thread = %+v", th)
	}
	if _, err := d.Handle("convo.get", json.RawMessage(`{"sid":"../../etc/passwd"}`)); err == nil {
		t.Fatal("path traversal in sid accepted")
	}
	if _, err := d.Handle("convo.get", json.RawMessage(`{"sid":"nope-not-real"}`)); err == nil {
		t.Fatal("unknown conversation must error")
	}
	d.Index = convo.NewIndex()
	d.Index.Refresh([]convo.Source{{SID: sid, Project: "p", Path: p, Size: 1, MTime: 1}})
	hits, _ := d.Handle("convo.search", json.RawMessage(`{"q":"upload timeout"}`))
	if b, _ := json.Marshal(hits); !strings.Contains(string(b), sid) {
		t.Fatalf("hits = %s", b)
	}
}
