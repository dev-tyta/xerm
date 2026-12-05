package store

import "testing"

func TestTranscriptRootRejectsPathLikeIDs(t *testing.T) {
	st := New(t.TempDir(), "")
	for _, sid := range []string{"../etc/passwd", "a/b", "", "x*", "..%2f"} {
		if _, _, ok := st.TranscriptRoot(sid); ok {
			t.Errorf("sid %q must not be looked up", sid)
		}
	}
}
