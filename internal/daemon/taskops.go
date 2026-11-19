package daemon

import (
	"encoding/json"
	"errors"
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
		return map[string]any{"tasks": list, "readonly": ro, "capacity": tasks.Capacity(free, 0, 800)}, nil
	case "task.add":
		var t tasks.Task
		if err := json.Unmarshal(raw, &t); err != nil {
			return nil, errors.New("bad arguments")
		}
		return d.Tasks.Add(t)
	case "task.update":
		var t tasks.Task
		if err := json.Unmarshal(raw, &t); err != nil {
			return nil, errors.New("bad arguments")
		}
		return d.Tasks.Update(t)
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
		return d.Tasks.SetState(a.ID, tasks.Cancelled)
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
	list, _, err := d.Tasks.Load()
	if err != nil {
		return nil, err
	}
	for _, t := range list {
		if t.ID != id {
			continue
		}
		if t.State != tasks.Queued {
			return nil, errors.New("only queued tasks can be started")
		}
		if !tasks.DepsReady(t, list) {
			return nil, errors.New("waiting for a task it depends on")
		}
		res, err := d.Starter.Launch(t)
		if err != nil && res.SessionID == "" {
			return nil, err
		}
		return d.Tasks.Start(id, res.SessionID)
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
		if ok, _ := d.TaskPolicy.AutoStart(t, list, now); ok {
			_, _ = d.startTask(t.ID) // a failed launch leaves it queued; retried next tick
			break                    // one at a time: capacity is re-checked by the launcher
		}
	}
}
