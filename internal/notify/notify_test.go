package notify

import (
	"strings"
	"testing"

	"xerm/internal/session"
)

type sent struct{ title, body, key string }

type rec struct{ got []sent }

func (r *rec) Send(title, body, key string) { r.got = append(r.got, sent{title, body, key}) }

func view(sid string, st session.Status) session.View {
	return session.View{SID: sid, Project: "clipxt", Status: st}
}

var waitingOnly = map[session.Status]bool{session.Waiting: true}

func TestNoNotificationOnFirstScan(t *testing.T) {
	r := &rec{}
	next := Watch(nil, []session.View{view("a", session.Waiting)}, r, waitingOnly)
	if len(r.got) != 0 {
		t.Fatalf("sent on first scan: %+v", r.got)
	}
	if next["a"] != session.Waiting {
		t.Fatalf("state not remembered: %v", next)
	}
}

func TestNotifiesOnTransitionToWaiting(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{view("a", session.Working)}, r, waitingOnly)
	Watch(prev, []session.View{view("a", session.Waiting)}, r, waitingOnly)
	if len(r.got) != 1 || !strings.Contains(r.got[0].title, "clipxt needs you") || r.got[0].key != "a" {
		t.Fatalf("sent = %+v", r.got)
	}
}

func TestNoDuplicateWhileStillWaiting(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{view("a", session.Working)}, r, waitingOnly)
	prev = Watch(prev, []session.View{view("a", session.Waiting)}, r, waitingOnly)
	Watch(prev, []session.View{view("a", session.Waiting)}, r, waitingOnly)
	if len(r.got) != 1 {
		t.Fatalf("sent %d times", len(r.got))
	}
}

func TestNotifyBodyUsesPendingSummary(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{view("a", session.Working)}, r, waitingOnly)
	v := view("a", session.Waiting)
	v.Now = &session.Pending{Summary: "Bash: rm -rf build"}
	Watch(prev, []session.View{v}, r, waitingOnly)
	if len(r.got) != 1 || r.got[0].body != "Bash: rm -rf build" {
		t.Fatalf("sent = %+v", r.got)
	}
}

func TestDoneNotificationOnlyWhenEnabled(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{view("a", session.Working)}, r, waitingOnly)
	Watch(prev, []session.View{view("a", session.Done)}, r, waitingOnly)
	if len(r.got) != 0 {
		t.Fatalf("done notified although not enabled: %+v", r.got)
	}
	r2 := &rec{}
	prev = Watch(nil, []session.View{view("a", session.Working)}, r2, map[session.Status]bool{session.Done: true})
	v := view("a", session.Done)
	v.Title = "Fix upload"
	Watch(prev, []session.View{v}, r2, map[session.Status]bool{session.Done: true})
	if len(r2.got) != 1 || !strings.Contains(r2.got[0].title, "finished") || r2.got[0].body != "Fix upload" {
		t.Fatalf("sent = %+v", r2.got)
	}
}

func TestNewSessionAppearingWaitingIsNotNotified(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, nil, r, waitingOnly)
	Watch(prev, []session.View{view("new", session.Waiting)}, r, waitingOnly)
	if len(r.got) != 0 {
		t.Fatalf("sent = %+v", r.got)
	}
}

var doneOnly = map[session.Status]bool{session.Done: true}

func claudeView(st session.Status, live bool) session.View {
	return session.View{SID: "c", Agent: "claude", Project: "xerm", Status: st, Live: live, Text: "Added the Toolbox.\nTests pass."}
}

func TestFinishedMeansWorkingThenDoneWhileStillRunning(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{claudeView(session.Working, true)}, r, doneOnly)
	Watch(prev, []session.View{claudeView(session.Done, true)}, r, doneOnly)
	if len(r.got) != 1 || r.got[0].title != "xerm finished" || r.got[0].body != "Added the Toolbox." {
		t.Fatalf("sent = %+v", r.got)
	}
}

func TestAClosedSessionIsNotAFinishedTask(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{claudeView(session.Working, true)}, r, doneOnly)
	Watch(prev, []session.View{claudeView(session.Done, false)}, r, doneOnly) // its process ended
	if len(r.got) != 0 {
		t.Fatalf("a closed session was announced as finished: %+v", r.got)
	}
}

func TestApprovingAPromptThatThenGoesQuietIsNotFinished(t *testing.T) {
	r := &rec{}
	prev := Watch(nil, []session.View{claudeView(session.Waiting, true)}, r, doneOnly)
	Watch(prev, []session.View{claudeView(session.Done, true)}, r, doneOnly)
	if len(r.got) != 0 {
		t.Fatalf("sent = %+v", r.got)
	}
}
