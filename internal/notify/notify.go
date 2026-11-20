// Package notify sends desktop notifications when an agent changes to a status the user cares about.
package notify

import (
	"os/exec"
	"strings"

	"xerm/internal/session"
)

// Notifier delivers one notification. key de-duplicates/replaces per agent.
type Notifier interface {
	Send(title, body, key string)
}

// Watch compares the new views with the previous status map and notifies once per transition into a
// watched status. It never notifies on the first scan (prev == nil) or for sessions first seen later.
// It returns the status map to pass to the next call.
func Watch(prev map[string]session.Status, views []session.View, n Notifier, on map[session.Status]bool) map[string]session.Status {
	next := make(map[string]session.Status, len(views))
	for _, v := range views {
		next[v.SID] = v.Status
		if prev == nil {
			continue
		}
		old, known := prev[v.SID]
		if !known || old == v.Status || !on[v.Status] {
			continue
		}
		// "Finished" means a session that was working and is still running now. A session that merely
		// ended (its process was closed) or that went quiet is not a finished task.
		if v.Status == session.Done && (v.Agent == "claude" || v.Agent == "opencode") && (old != session.Working || !v.Live) {
			continue
		}
		title, body := message(v)
		n.Send(title, body, v.SID)
	}
	return next
}

func message(v session.View) (title, body string) {
	if v.Status == session.Waiting {
		body = "Waiting for approval or input"
		if v.Now != nil && v.Now.Summary != "" {
			body = v.Now.Summary
		}
		return v.Project + " needs you", body
	}
	if v.Status == session.Done {
		body = firstLine(v.Text)
		if body == "" {
			body = v.Title
		}
		return v.Project + " finished", body
	}
	body = v.Title
	if body == "" {
		body = v.Prompt
	}
	return v.Project + " is " + string(v.Status), body
}

// Exec sends notifications with notify-send.
type Exec struct{ Prefix string }

// Send implements Notifier. It never blocks and ignores a missing notify-send.
func (e Exec) Send(title, body, key string) {
	if e.Prefix != "" {
		title = e.Prefix + ": " + title
	}
	body = strings.Join(strings.Fields(body), " ")
	if r := []rune(body); len(r) > 200 {
		body = string(r[:200])
	}
	id := key
	if len(id) > 12 {
		id = id[:12]
	}
	cmd := exec.Command("notify-send", "-a", "xerm", "-i", "xerm", "-t", "8000",
		"-h", "string:x-canonical-private-synchronous:agent-"+id, title, body)
	if cmd.Start() == nil {
		go cmd.Wait()
	}
}

func firstLine(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if r := []rune(s); len(r) > 140 {
		s = string(r[:140]) + "…"
	}
	return s
}
