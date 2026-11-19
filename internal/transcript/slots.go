package transcript

import (
	"bufio"
	"encoding/json"
	"os"
	"time"
)

// Slots streams a whole transcript and counts events per 10-minute slot (unix/600) at or after from.
// It also returns the first cwd seen. Unlike Reader it never skips the middle of a large file, which
// is what history backfill needs; memory stays at one line.
func Slots(path string, from int64) (string, map[int64]int, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", nil, err
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), maxLine)
	out := map[int64]int{}
	cwd := ""
	for sc.Scan() {
		var l struct {
			TS  string `json:"timestamp"`
			CWD string `json:"cwd"`
		}
		if json.Unmarshal(sc.Bytes(), &l) != nil || l.TS == "" {
			continue
		}
		if cwd == "" {
			cwd = l.CWD
		}
		t, err := time.Parse(time.RFC3339, l.TS)
		if err != nil || t.Unix() < from {
			continue
		}
		out[t.Unix()/600]++
	}
	return cwd, out, nil // a line over maxLine ends the scan early; what was read still counts
}
