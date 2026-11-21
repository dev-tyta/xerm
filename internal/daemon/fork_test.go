package daemon

import (
	"testing"

	"xerm/internal/panes"
	"xerm/internal/session"
)

func TestResumedFromSessionIsHiddenOnlyWhileTheNewOneRuns(t *testing.T) {
	d := &Daemon{Panes: &panes.Resolver{}}
	views := []session.View{{SID: "old", Status: session.Done}, {SID: "new", Status: session.Working, Live: true}, {SID: "other", Status: session.Done}}
	if got := d.dropResumedFrom(views); len(got) != 3 {
		t.Fatalf("no forks known, nothing hidden: %v", got)
	}
	d.Panes = panes.NewForTest(map[string]string{"old": "new"})
	got := d.dropResumedFrom(views)
	if len(got) != 2 || got[0].SID != "new" || got[1].SID != "other" {
		t.Fatalf("got %v", got)
	}
	views[1].Live = false // the new one stopped: the old conversation is listed again
	if got := d.dropResumedFrom(views); len(got) != 3 {
		t.Fatalf("old session hidden although nothing runs: %v", got)
	}
}
