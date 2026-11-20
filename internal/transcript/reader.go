package transcript

import (
	"bytes"
	"io"
	"os"

	"xerm/internal/session"
)

const (
	// BigFile: transcripts larger than this are read as head + tail only.
	BigFile = 24 << 20
	// HeadBytes is read from the start of a big file for cwd, title and start time.
	HeadBytes = 256 << 10
	// TailBytes is read from the end of a big file for current state.
	TailBytes = 8 << 20

	maxLine = 3 << 20
)

// Reader incrementally reads one transcript file, applying only complete new lines.
type Reader struct {
	path   string
	offset int64
	// BytesRead counts bytes read from the file over the Reader's lifetime (for tests and diagnostics).
	BytesRead int64
}

// NewReader returns a Reader for the transcript at path.
func NewReader(path string) *Reader { return &Reader{path: path} }

// Poll applies any new complete lines to s and reports whether anything was applied.
func (r *Reader) Poll(s *session.Session) (bool, error) {
	fi, err := os.Stat(r.path)
	if err != nil {
		return false, err
	}
	size := fi.Size()
	if size < r.offset { // truncated or replaced: start over
		*s = session.Session{}
		r.offset = 0
	}
	if size == r.offset {
		return false, nil
	}
	f, err := os.Open(r.path)
	if err != nil {
		return false, err
	}
	defer f.Close()

	changed := false
	if r.offset == 0 && size > BigFile {
		head := make([]byte, HeadBytes)
		n, _ := f.ReadAt(head, 0)
		r.BytesRead += int64(n)
		if i := bytes.LastIndexByte(head[:n], '\n'); i >= 0 {
			changed = feed(s, head[:i]) || changed
		}
		start := size - TailBytes
		tail := make([]byte, TailBytes)
		n, _ = f.ReadAt(tail, start)
		r.BytesRead += int64(n)
		tail = tail[:n]
		if i := bytes.IndexByte(tail, '\n'); i >= 0 { // drop the partial line at the cut
			start += int64(i) + 1
		}
		r.offset = start
		s.Tasks, s.TaskIDs, s.NextTaskID = nil, nil, 0 // plan state from the skipped middle is unknown
	}

	chunk, err := io.ReadAll(io.NewSectionReader(f, r.offset, size-r.offset))
	r.BytesRead += int64(len(chunk))
	if err != nil {
		return changed, err
	}
	end := bytes.LastIndexByte(chunk, '\n')
	if end < 0 { // no complete line yet
		return changed, nil
	}
	r.offset += int64(end) + 1
	return feed(s, chunk[:end]) || changed, nil
}

// feed applies every line in data; malformed lines are skipped.
func feed(s *session.Session, data []byte) bool {
	applied := false
	for _, line := range bytes.Split(data, []byte{'\n'}) {
		if len(line) == 0 || len(line) > maxLine || bytes.HasPrefix(line, []byte(`{"type":"api-request`)) {
			continue
		}
		if name, isAtt := attachmentHook(line); isAtt { // attachments are big (hook output, prompts); only the hook name matters
			if name != "" {
				incr(&s.Method.Hooks, name)
			}
			continue
		}
		if len(line) > fastMin && applyToolResult(s, line) {
			applied = true
			continue
		}
		if err := Apply(s, line); err == nil {
			applied = true
		}
	}
	return applied
}

var (
	attKey  = []byte(`"attachment":{`)
	hookKey = []byte(`"hookName":"`)
)

// attachmentHook recognises an attachment record from the start of the line and returns its hook name
// without decoding the whole (often very large) record. isAtt is false for any other kind of line.
func attachmentHook(line []byte) (name string, isAtt bool) {
	head := line
	if len(head) > 600 {
		head = head[:600]
	}
	if !bytes.Contains(head, attKey) {
		return "", false
	}
	// the name can sit after a large field (hook output), so look through the whole line: the raw key cannot
	// occur inside a JSON string, where its quotes would be escaped
	i := bytes.Index(line, hookKey)
	if i < 0 {
		return "", true
	}
	rest := line[i+len(hookKey):]
	if len(rest) > 200 {
		rest = rest[:200]
	}
	j := bytes.IndexByte(rest, '"')
	if j < 0 || bytes.IndexByte(rest[:j], '\\') >= 0 {
		return "", false // an escaped or cut name: let the full decoder handle the line
	}
	return string(rest[:j]), true
}

// fastMin is the line size from which a tool result is handled without a full JSON decode.
const fastMin = 32 << 10

var (
	headUser  = []byte(`"isSidechain":false`)
	userMsg   = []byte(`"type":"user","message":{"role":"user","content":[{"tool_use_id":"`)
	resultTyp = []byte(`"type":"tool_result"`)
	tsKey     = []byte(`","timestamp":"`)
	uuidKey   = []byte(`"uuid":"`)
	cwdKey    = []byte(`"cwd":"`)
	branchKey = []byte(`"gitBranch":"`)
)

// applyToolResult handles a large tool-result line (command output, file contents, screenshots: often
// hundreds of kilobytes) by reading only the few fields the session state needs, which sit at known places
// in the record: the tool id near the start, the timestamp right after the record's uuid, the working folder
// and branch near the end. Anything that does not look exactly like that returns false and is decoded in full,
// so the fast path can only ever skip work, never change what is learned.
func applyToolResult(s *session.Session, line []byte) bool {
	head := line
	if len(head) > 900 {
		head = head[:900]
	}
	if !bytes.Contains(head, headUser) || bytes.Count(line, resultTyp) != 1 {
		return false
	}
	i := bytes.Index(head, userMsg)
	if i < 0 {
		return false
	}
	rest := head[i+len(userMsg):]
	j := bytes.IndexByte(rest, '"')
	if j < 0 || j > 80 {
		return false
	}
	toolID := string(rest[:j])
	// timestamp: the key right after the record's own uuid (36 characters)
	k := bytes.Index(line, tsKey)
	if k < len(uuidKey)+36 || !bytes.Equal(line[k-36-len(uuidKey):k-36], uuidKey) {
		return false
	}
	tsStart := k + len(tsKey)
	if tsStart+19 > len(line) {
		return false
	}
	ts := parseTS(string(line[tsStart : tsStart+19]))
	tail := line
	if len(tail) > 700 {
		tail = tail[len(tail)-700:]
	}
	cwd, branch := tailString(tail, cwdKey), tailString(tail, branchKey)
	if ts > 0 {
		if ts > s.LastTS {
			s.LastTS = ts
		}
		if s.FirstTS == 0 {
			s.FirstTS = ts
		}
	}
	if cwd != "" && s.CWD == "" {
		s.CWD = cwd
	}
	if branch != "" && branch != "HEAD" {
		s.Branch = branch
	}
	if s.Pending != nil && toolID == s.Pending.ID {
		s.Pending = nil
	}
	return true
}

// tailString returns the value of the last `"key":"value"` in b (no escapes expected; "" otherwise).
func tailString(b, key []byte) string {
	i := bytes.LastIndex(b, key)
	if i < 0 {
		return ""
	}
	v := b[i+len(key):]
	j := bytes.IndexByte(v, '"')
	if j < 0 || bytes.IndexByte(v[:j], '\\') >= 0 {
		return ""
	}
	return string(v[:j])
}
