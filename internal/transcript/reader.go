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
		if err := Apply(s, line); err == nil {
			applied = true
		}
	}
	return applied
}
