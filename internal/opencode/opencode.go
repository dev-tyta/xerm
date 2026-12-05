// Package opencode reads OpenCode's sessions so they can sit on the board next to Claude's. OpenCode keeps
// them in an SQLite database; Go's standard library cannot open one, so a short Python script (python3 ships
// with sqlite3) reads it read-only and prints JSON. It runs only when the database has changed.
package opencode

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"xerm/internal/session"
)

const script = `
import sqlite3, sys, json
db, since = sys.argv[1], int(sys.argv[2])
c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
out = []
for r in c.execute("select id, directory, title, model, cost, tokens_input, tokens_output, time_created, time_updated, time_busy, time_idle "
                   "from session_v2 where parent_id is null and time_archived is null and time_updated >= ? order by time_updated desc limit 40", (since,)):
    sid = r[0]
    def last(kind):
        row = c.execute("select data from session_message where session_id=? and type=? order by seq desc limit 1", (sid, kind)).fetchone()
        return json.loads(row[0]) if row else {}
    user, asst = last("user"), last("assistant")
    text = ""
    for part in asst.get("content") or []:
        if part.get("type") == "text":
            text = part.get("text", "")
    model = r[3]
    try:
        model = json.loads(model).get("id", "")
    except Exception:
        pass
    out.append({"id": sid, "dir": r[1], "title": r[2] or "", "model": model, "cost": r[4] or 0, "tin": r[5] or 0, "tout": r[6] or 0,
                "created": r[7], "updated": r[8], "busy": r[9] or 0, "idle": r[10] or 0,
                "prompt": user.get("text", ""), "text": text})
print(json.dumps(out))
`

// Reader returns the sessions of the last hours. Results are cached until the database files change.
type Reader struct {
	DB    string // default ~/.local/share/opencode/opencode.db
	Hours float64

	mu     sync.Mutex
	sig    string
	cached []row
	at     time.Time
}

type row struct {
	ID      string  `json:"id"`
	Dir     string  `json:"dir"`
	Title   string  `json:"title"`
	Model   string  `json:"model"`
	Cost    float64 `json:"cost"`
	TIn     int     `json:"tin"`
	TOut    int     `json:"tout"`
	Created int64   `json:"created"`
	Updated int64   `json:"updated"`
	Busy    int64   `json:"busy"`
	Idle    int64   `json:"idle"`
	Prompt  string  `json:"prompt"`
	Text    string  `json:"text"`
}

func (r *Reader) db() string {
	if r.DB != "" {
		return r.DB
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".local", "share", "opencode", "opencode.db")
}

func stamp(p string) string {
	var b strings.Builder
	for _, f := range []string{p, p + "-wal"} {
		if fi, err := os.Stat(f); err == nil {
			b.WriteString(fi.ModTime().String() + "|")
		}
	}
	return b.String()
}

// Views returns OpenCode's recent sessions as board entries. A missing database or python3 gives none.
func (r *Reader) Views(now time.Time) []session.View {
	p := r.db()
	sig := stamp(p)
	if sig == "" {
		return nil
	}
	hours := r.Hours
	if hours == 0 {
		hours = 12
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	// the busy/idle state changes with the WAL; the age line only needs a refresh now and then
	if sig != r.sig || now.Sub(r.at) > 30*time.Second {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		since := now.Add(-time.Duration(hours * float64(time.Hour))).UnixMilli()
		out, err := exec.CommandContext(ctx, "python3", "-I", "-c", script, p, itoa(since)).Output()
		var rows []row
		if err == nil && json.Unmarshal(out, &rows) == nil {
			r.cached, r.sig, r.at = rows, sig, now
		} else if r.cached == nil {
			return nil
		}
	}
	var out []session.View
	for _, x := range r.cached {
		out = append(out, toView(x, now))
	}
	return out
}

func itoa(n int64) string { b, _ := json.Marshal(n); return string(b) }

func toView(x row, now time.Time) session.View {
	st := session.Done
	if x.Busy > x.Idle && now.UnixMilli()-x.Updated < 20*60*1000 { // busy since it last went idle, and not a stale flag
		st = session.Working
	}
	age := int(now.Unix() - x.Updated/1000)
	if age < 0 {
		age = 0
	}
	title := x.Title
	if title == "" {
		title = firstLine(x.Prompt)
	}
	return session.View{SID: x.ID, Agent: "opencode", Project: filepath.Base(x.Dir), CWD: x.Dir, Title: title, Prompt: x.Prompt, Text: x.Text,
		Status: st, AgeSec: age, FirstTS: x.Created / 1000, LastTS: x.Updated / 1000, CostUSD: x.Cost,
		Method: session.Method{Model: x.Model}, Account: "OpenCode"}
}

func firstLine(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if r := []rune(s); len(r) > 80 {
		s = string(r[:80])
	}
	return s
}

const threadScript = `
import sqlite3, sys, json
db = sys.argv[1]
req = json.load(sys.stdin)  # the session id and count come on stdin, never on the command line
sid, n = str(req["sid"]), int(req["n"])
c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
rows = c.execute("select type, data, time_created from session_message where session_id=? and type in ('user','assistant') order by seq desc limit ?", (sid, n)).fetchall()
out = []
for typ, data, ts in reversed(rows):
    d = json.loads(data)
    if typ == "user":
        text = d.get("text", "")
    else:
        text = "\n".join(p.get("text", "") for p in (d.get("content") or []) if p.get("type") == "text")
    out.append({"role": typ, "text": text, "ts": ts})
print(json.dumps(out))
`

// Turn is one message of an OpenCode conversation.
type Turn struct {
	Role string `json:"role"`
	Text string `json:"text"`
	TS   int64  `json:"ts"`
}

var safeSID = regexp.MustCompile(`^[A-Za-z0-9._-]{1,80}$`) // session ids are never paths or options

// Thread returns the last n user and assistant messages of one session, oldest first.
func (r *Reader) Thread(sid string, n int) ([]Turn, error) {
	if !safeSID.MatchString(sid) {
		return nil, errors.New("bad session id")
	}
	if n <= 0 || n > 60 {
		n = 12
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	req, _ := json.Marshal(map[string]any{"sid": sid, "n": n})
	cmd := exec.CommandContext(ctx, "python3", "-I", "-c", threadScript, r.db())
	cmd.Stdin = bytes.NewReader(req)
	out, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	var turns []Turn
	if err := json.Unmarshal(out, &turns); err != nil {
		return nil, err
	}
	return turns, nil
}
