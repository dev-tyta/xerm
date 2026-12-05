package opencode

import "testing"

func TestThreadRejectsBadSessionIDs(t *testing.T) {
	r := &Reader{DB: "/nonexistent.db"}
	for _, sid := range []string{"", "a b", "x;rm", "../x", "'; drop"} {
		if _, err := r.Thread(sid, 5); err == nil || err.Error() != "bad session id" {
			t.Errorf("sid %q: got %v", sid, err)
		}
	}
}
