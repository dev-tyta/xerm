package daemon

import (
	"encoding/json"
	"errors"
	"regexp"
	"time"

	"xerm/internal/launcher"
	"xerm/internal/session"
	"xerm/internal/tasks"
)

// Starter launches an approved task (launcher.Launcher in production).
type Starter interface {
	Launch(t tasks.Task) (launcher.Result, error)
}

func (d *Daemon) taskOp(op string, raw json.RawMessage) (any, error) {
	if d.Tasks == nil {
		return nil, errors.New("tasks are not enabled")
	}
	switch op {
	case "task.list":
		list, ro, err := d.Tasks.Load()
		if err != nil {
			return nil, err
		}
		if list == nil {
			list = []tasks.Task{}
		}
		free := 0
		if d.FreeMB != nil {
			free = d.FreeMB()
		}
		return map[string]any{"tasks": list, "readonly": ro, "capacity": tasks.Capacity(free, 0, 400)}, nil
	case "task.add":
		var t tasks.Task
		if err := json.Unmarshal(raw, &t); err != nil {
			return nil, errors.New("bad arguments")
		}
		t.ConfigDir, t.Account = "", "" // the account is chosen by xerm when the task starts, never by a client
		return d.Tasks.Add(t)
	case "task.update":
		var t tasks.Task
		if err := json.Unmarshal(raw, &t); err != nil {
			return nil, errors.New("bad arguments")
		}
		t.ConfigDir, t.Account = "", ""
		return d.Tasks.Update(t)
	}
	switch op {
	case "task.claim":
		return d.claimTask(raw)
	case "task.progress":
		var a struct {
			ID   string `json:"id"`
			Note string `json:"note"`
			Done bool   `json:"done"`
			SID  string `json:"session_id"`
		}
		if err := json.Unmarshal(raw, &a); err != nil || a.ID == "" {
			return nil, errors.New("id is required")
		}
		if a.SID != "" { // an agent that says who it is may only report on its own task
			if list, _, err := d.Tasks.Load(); err == nil {
				for _, t := range list {
					if t.ID == a.ID && t.SessionID != "" && t.SessionID != a.SID {
						return nil, errors.New("this task belongs to another session")
					}
				}
			}
		}
		return d.Tasks.Progress(a.ID, a.Note, a.Done)
	}
	var a struct {
		ID string `json:"id"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.ID == "" {
		return nil, errors.New("id is required")
	}
	switch op {
	case "task.queue":
		return d.Tasks.SetState(a.ID, tasks.Queued)
	case "task.cancel":
		return d.cancelTask(a.ID)
	case "task.approve", "task.start":
		return d.startTask(a.ID)
	}
	return nil, errors.New("unknown op")
}

// startTask is the only path that launches an agent: an explicit approval, or the within-hours policy.
func (d *Daemon) startTask(id string) (any, error) {
	if d.Starter == nil {
		return nil, errors.New("launcher not configured")
	}
	d.startMu.Lock() // one start at a time: Load, Launch and Start must not interleave
	defer d.startMu.Unlock()
	list, ro, err := d.Tasks.Load()
	if err != nil {
		return nil, err
	}
	if ro {
		return nil, errors.New("tasks file was written by a newer xerm; refusing to start anything")
	}
	for _, t := range list {
		if t.ID != id {
			continue
		}
		if t.Schedule != "" {
			return nil, errors.New("this is a recurring template: its due runs are queued automatically, approve those")
		}
		if t.State != tasks.Queued {
			return nil, errors.New("only queued tasks can be started")
		}
		if !tasks.DepsReady(t, list) {
			return nil, errors.New("waiting for a task it depends on")
		}
		if err := d.applyAccount(&t, ""); err != nil {
			return nil, err
		}
		res, err := d.Starter.Launch(t)
		if err != nil && res.SessionID == "" {
			return nil, err
		}
		return d.Tasks.Start(id, res.SessionID, res.Tmux)
	}
	return nil, errors.New("unknown task")
}

func (d *Daemon) taskTick(now time.Time, views []session.View) {
	if d.Tasks == nil {
		return
	}
	list, ro, err := d.Tasks.Load()
	if err != nil || ro {
		return
	}
	if _, err := d.Tasks.SpawnDue(now, d.TaskPolicy.Location()); err == nil {
		list, _, _ = d.Tasks.Load()
	}
	status := map[string]session.Status{}
	for _, v := range views {
		status[v.SID] = v.Status
	}
	for _, t := range list {
		if t.State == tasks.Running && t.SessionID != "" && status[t.SessionID] == session.Done {
			_, _ = d.Tasks.SetState(t.ID, tasks.Done)
		}
	}
	for _, t := range list {
		if until, bad := d.failedUntil[t.ID]; bad && now.Before(until) {
			continue
		}
		if ok, _ := d.TaskPolicy.AutoStart(t, list, now); ok {
			if _, err := d.startTask(t.ID); err != nil {
				if d.failedUntil == nil {
					d.failedUntil = map[string]time.Time{}
				}
				d.failedUntil[t.ID] = now.Add(5 * time.Minute) // back off; do not block the rest of the queue
				continue
			}
			break // one at a time: the next tick re-checks free memory
		}
	}
}

// ReservedMB is the memory promised to agents started in the last two minutes, which are not yet
// resident and so not yet visible in free memory.
func (d *Daemon) ReservedMB(now time.Time) int {
	if d.Tasks == nil {
		return 0
	}
	list, _, _ := d.Tasks.Load()
	sum := 0
	for _, t := range list {
		if t.State == tasks.Running && now.Unix()-t.StartedAt < 120 {
			mb := t.MemMB
			if mb == 0 {
				mb = tasks.DefaultAgentMB
			}
			sum += mb
		}
	}
	return sum
}

// agentStart launches an interactive Claude session in a directory the user picked. The click is the
// approval; nothing else calls it.
func (d *Daemon) agentStart(raw json.RawMessage) (any, error) {
	if d.Starter == nil {
		return nil, errors.New("launcher not configured")
	}
	var a struct {
		Project string `json:"project"`
		Mode    string `json:"mode"`
		Resume  string `json:"resume"`
		Account string `json:"account"`
		Agent   string `json:"agent"`
		Model   string `json:"model"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.Project == "" {
		return nil, errors.New("project is required")
	}
	if a.Agent == "opencode" { // another tool: no Claude account, no Claude session to resume
		t := tasks.Task{ID: "adhoc", Title: "interactive", Project: a.Project, Agent: "opencode", Model: a.Model}
		if err := t.Validate(); err != nil {
			return nil, err
		}
		d.startMu.Lock()
		defer d.startMu.Unlock()
		res, err := d.Starter.Launch(t)
		if err != nil {
			return nil, err
		}
		return map[string]string{"tmux": res.Tmux, "sid": res.SessionID, "account": "OpenCode"}, nil
	}
	t := tasks.Task{ID: "adhoc", Title: "interactive", Project: a.Project, Mode: a.Mode, Resume: a.Resume}
	if err := t.Validate(); err != nil { // validate first: nothing may be copied for a bad request
		return nil, err
	}
	if err := d.applyAccount(&t, a.Account); err != nil {
		return nil, err
	}
	if err := t.Validate(); err != nil {
		return nil, err
	}
	d.startMu.Lock()
	defer d.startMu.Unlock()
	res, err := d.Starter.Launch(t)
	if err != nil {
		return nil, err
	}
	return map[string]string{"tmux": res.Tmux, "sid": res.SessionID, "account": t.Account}, nil
}

// cancelTask cancels a task and, if its agent is running, stops it (the agent would otherwise keep working).
func (d *Daemon) cancelTask(id string) (any, error) {
	list, _, err := d.Tasks.Load()
	if err != nil {
		return nil, err
	}
	var tmux string
	for _, t := range list {
		if t.ID == id && t.State == tasks.Running {
			tmux = t.Tmux
		}
	}
	out, err := d.Tasks.SetState(id, tasks.Cancelled)
	if err == nil && tmux != "" && d.Cmd != nil {
		_, _ = d.Cmd.Output("tmux", "kill-session", "-t", "="+tmux)
	}
	return out, err
}

var sessionIDRe = regexp.MustCompile(`^[0-9a-fA-F-]{8,64}$`)

// claimTask lets an agent that is already running take over a queued task instead of xerm launching a new
// one. It is allowed only where xerm itself may start a queued task unasked (the within-hours policy), so a
// claim can never be a way around your approval.
func (d *Daemon) claimTask(raw json.RawMessage) (any, error) {
	var a struct {
		ID  string `json:"id"`
		SID string `json:"session_id"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.ID == "" {
		return nil, errors.New("id is required")
	}
	if a.SID != "" && !sessionIDRe.MatchString(a.SID) {
		return nil, errors.New("session_id is not a session id")
	}
	d.startMu.Lock()
	defer d.startMu.Unlock()
	list, ro, err := d.Tasks.Load()
	if err != nil {
		return nil, err
	}
	if ro {
		return nil, errors.New("tasks are read-only (written by a newer xerm)")
	}
	for _, t := range list {
		if t.ID != a.ID {
			continue
		}
		if t.Schedule != "" {
			return nil, errors.New("a recurring template cannot be claimed; its queued copies can")
		}
		if ok, why := d.TaskPolicy.AutoStart(t, list, time.Now()); !ok {
			return nil, errors.New("this task cannot be claimed: " + why + "; ask your user to approve it in xerm")
		}
		return d.Tasks.Start(a.ID, a.SID, "")
	}
	return nil, errors.New("unknown task")
}
