package daemon

import (
	"encoding/json"
	"errors"
	"strconv"
	"sync"
	"time"
)

// browserBroker carries agent requests to the xerm window, which owns the web views, and the answers back.
// The window asks for work with browser.next (a long poll) and answers with browser.reply; an agent's tool
// call arrives as browser.call and waits for that answer.
type browserBroker struct {
	mu       sync.Mutex
	queue    chan browserReq
	pending  map[string]chan browserResp
	lastPoll time.Time
	seq      int
}

type browserReq struct {
	ID     string          `json:"id"`
	Action string          `json:"action"`
	Args   json.RawMessage `json:"args,omitempty"`
	Agent  string          `json:"agent,omitempty"`
	// Session is the agent's session id, so the window can show which conversation is driving the browser.
	Session string `json:"session,omitempty"`
}

type browserResp struct {
	Result json.RawMessage `json:"result,omitempty"`
	Error  string          `json:"error,omitempty"`
}

const (
	browserPollWait  = 20 * time.Second
	browserAliveFor  = 45 * time.Second
	browserCallLimit = 60 * time.Second
)

func (b *browserBroker) init() {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.queue == nil {
		b.queue = make(chan browserReq, 16)
		b.pending = map[string]chan browserResp{}
	}
}

// browserOp serves browser.call, browser.next, browser.reply and browser.status.
func (d *Daemon) browserOp(op string, raw json.RawMessage) (any, error) {
	b := &d.browser
	b.init()
	switch op {
	case "browser.status":
		b.mu.Lock()
		defer b.mu.Unlock()
		return map[string]bool{"open": time.Since(b.lastPoll) < browserAliveFor}, nil
	case "browser.next":
		b.mu.Lock()
		b.lastPoll = time.Now()
		b.mu.Unlock()
		select {
		case r := <-b.queue:
			return r, nil
		case <-time.After(browserPollWait):
			b.mu.Lock()
			b.lastPoll = time.Now()
			b.mu.Unlock()
			return map[string]string{}, nil
		}
	case "browser.reply":
		var a struct {
			ID     string          `json:"id"`
			Result json.RawMessage `json:"result"`
			Error  string          `json:"error"`
		}
		if err := json.Unmarshal(raw, &a); err != nil || a.ID == "" {
			return nil, errors.New("bad arguments")
		}
		b.mu.Lock()
		ch := b.pending[a.ID]
		delete(b.pending, a.ID)
		b.mu.Unlock()
		if ch != nil {
			ch <- browserResp{Result: a.Result, Error: a.Error}
		}
		return map[string]bool{"ok": true}, nil
	}
	// browser.call
	var a struct {
		Action  string          `json:"action"`
		Args    json.RawMessage `json:"args"`
		Agent   string          `json:"agent"`
		Session string          `json:"session"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.Action == "" || len(a.Action) > 40 {
		return nil, errors.New("action is required")
	}
	b.mu.Lock()
	if time.Since(b.lastPoll) > browserAliveFor {
		b.mu.Unlock()
		return nil, errors.New("the xerm window is not open: start it with `xerm focus`")
	}
	b.seq++
	id := strconv.Itoa(b.seq) + "-" + strconv.FormatInt(time.Now().UnixNano()%100000, 10)
	ch := make(chan browserResp, 1)
	b.pending[id] = ch
	b.mu.Unlock()
	select {
	case b.queue <- browserReq{ID: id, Action: a.Action, Args: a.Args, Agent: a.Agent, Session: a.Session}:
	default:
		b.mu.Lock()
		delete(b.pending, id)
		b.mu.Unlock()
		return nil, errors.New("the browser is busy with other requests")
	}
	select {
	case r := <-ch:
		if r.Error != "" {
			return nil, errors.New(r.Error)
		}
		if r.Result == nil {
			return map[string]bool{"ok": true}, nil
		}
		return r.Result, nil
	case <-time.After(browserCallLimit):
		b.mu.Lock()
		delete(b.pending, id)
		b.mu.Unlock()
		return nil, errors.New("the xerm browser did not answer in time")
	}
}
