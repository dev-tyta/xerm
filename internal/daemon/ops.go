package daemon

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"xerm/internal/approve"
	"xerm/internal/panes"
	"xerm/internal/session"
)

// Handle serves the extra IPC operations: panes, inspect, approve, send.
func (d *Daemon) Handle(op string, raw json.RawMessage) (any, error) {
	var a struct {
		SID    string `json:"sid"`
		Expect string `json:"expect"`
		Mode   string `json:"mode"`
		Text   string `json:"text"`
	}
	if len(raw) > 0 {
		if err := json.Unmarshal(raw, &a); err != nil {
			return nil, errors.New("bad arguments")
		}
	}
	if strings.HasPrefix(op, "graph.") {
		return d.graphOp(op, raw)
	}
	if strings.HasPrefix(op, "convo.") {
		return d.convoOp(op, raw)
	}
	if strings.HasPrefix(op, "accounts.") {
		return d.accountOp(op, raw)
	}
	if op == "agent.start" {
		return d.agentStart(raw)
	}
	if strings.HasPrefix(op, "task.") {
		return d.taskOp(op, raw)
	}
	if strings.HasPrefix(op, "hours.") || strings.HasPrefix(op, "report.") || strings.HasPrefix(op, "waka.") {
		return d.hoursOp(op, raw)
	}
	if op == "session.close" || op == "session.idle" || op == "reap.setting" {
		return d.closeOp(op, raw)
	}
	if strings.HasPrefix(op, "vpn.") {
		return d.vpnOp(op, raw)
	}
	if op == "net.test" || op == "net.status" {
		if d.Net == nil {
			return nil, errors.New("network test is not available")
		}
		if op == "net.test" {
			d.Net.Start(context.Background())
		}
		return d.Net.Status(), nil
	}
	if op == "browser.call" || op == "browser.next" || op == "browser.reply" || op == "browser.status" {
		return d.browserOp(op, raw)
	}
	if op == "mcp.log" {
		return d.mcpLog(raw)
	}
	if op == "mcp.status" {
		return d.mcpStatus()
	}
	if op == "memory.add" || op == "memory.recall" {
		return d.memoryOp(op, raw)
	}
	if op == "history.list" || op == "history.get" || op == "history.reindex" {
		return d.historyOp(op, raw)
	}
	if op == "agent.restart" {
		return d.agentRestart(raw)
	}
	if op == "agent.switches" {
		return d.switchList(), nil
	}
	if op == "agent.switch" {
		return d.agentSwitch(raw)
	}
	if op == "agent.return" {
		return d.agentReturn(raw)
	}
	if op == "settings.get" || op == "style.setting" || op == "waka.report" {
		return d.settingsOp(op, raw)
	}
	if strings.HasPrefix(op, "phone.") {
		return d.phoneOp(op, raw)
	}
	if op == "notify.setting" {
		return d.notifyOp(raw)
	}
	if op == "toolbox.get" {
		return d.toolboxOp()
	}
	if op == "approve.list" || op == "approve.setting" {
		return d.approveBulkOp(op, raw)
	}
	switch op {
	case "panes":
		return d.paneMap(), nil
	case "inspect", "approve", "send", "interrupt":
		v, pane, err := d.managed(a.SID)
		if err != nil {
			return nil, err
		}
		switch op {
		case "inspect":
			return d.Approvals.Inspect(pane.Target(), v.CWD)
		case "approve":
			return d.Approvals.Approve(approve.Request{Target: pane.Target(), Agent: v.Agent, Project: v.CWD, ExpectCommand: a.Expect, Mode: a.Mode})
		case "interrupt":
			// Escape stops what the agent is doing right now (Claude Code's own interrupt key); the conversation stays.
			if _, err := d.Cmd.Output("tmux", "send-keys", "-t", pane.Target(), "Escape"); err != nil {
				return nil, err
			}
			return map[string]bool{"interrupted": true}, nil
		default:
			return d.sendText(pane, a.Text)
		}
	}
	return nil, errors.New("unknown op")
}

func (d *Daemon) views() []session.View {
	d.mu.Lock()
	defer d.mu.Unlock()
	return append([]session.View(nil), d.reply.Sessions...)
}

func (d *Daemon) paneMap() map[string]panes.Pane {
	if d.Panes == nil {
		return map[string]panes.Pane{}
	}
	return d.resolvePanes(d.views())
}

// resolvePanes maps sessions to their tmux panes, reusing a recent answer (the window asks several times a
// second; tmux and /proc need not be walked each time).
func (d *Daemon) resolvePanes(views []session.View) map[string]panes.Pane {
	if d.Panes == nil {
		return map[string]panes.Pane{}
	}
	if d.PaneCacheTTL > 0 {
		d.paneMu.Lock()
		defer d.paneMu.Unlock()
		if d.paneAt.IsZero() || time.Since(d.paneAt) > d.PaneCacheTTL {
			d.paneCache, d.paneAt = d.Panes.Resolve(views), time.Now()
		}
		return d.paneCache
	}
	return d.Panes.Resolve(views)
}

// managed finds a session and its tmux pane; agents outside tmux are refused (read-only).
func (d *Daemon) managed(sid string) (session.View, panes.Pane, error) {
	if d.Approvals == nil {
		return session.View{}, panes.Pane{}, errors.New("approvals not configured")
	}
	for _, v := range d.views() {
		if v.SID != sid {
			continue
		}
		p, ok := d.paneMap()[sid]
		if !ok || p.Tmux == "" {
			return v, panes.Pane{}, errors.New("agent is not managed by xerm (not in a tmux pane): read-only")
		}
		return v, p, nil
	}
	return session.View{}, panes.Pane{}, errors.New("unknown agent")
}

func (d *Daemon) sendText(p panes.Pane, text string) (any, error) {
	text = strings.ReplaceAll(strings.ReplaceAll(text, "\r\n", "\n"), "\r", "\n")
	text = strings.Trim(text, "\n")
	if strings.TrimSpace(text) == "" {
		return nil, errors.New("empty text")
	}
	if len(text) > 8000 {
		return nil, errors.New("text too long")
	}
	// Typing into a permission prompt would pick an option (e.g. "2" = don't ask again) with no log entry.
	if in, err := d.Approvals.Inspect(p.Target(), ""); err != nil {
		return nil, err
	} else if in.OK {
		return nil, errors.New("a permission prompt is waiting: answer it with Approve or in the terminal first")
	}
	// Enter submits in Claude's terminal, so a line break inside the prompt is typed as backslash + Enter, which Claude Code turns into a new line
	for i, line := range strings.Split(text, "\n") {
		if i > 0 {
			if _, err := d.Cmd.Output("tmux", "send-keys", "-t", p.Target(), "-l", "--", "\\"); err != nil {
				return nil, err
			}
			if _, err := d.Cmd.Output("tmux", "send-keys", "-t", p.Target(), "Enter"); err != nil {
				return nil, err
			}
		}
		if line == "" {
			continue
		}
		if _, err := d.Cmd.Output("tmux", "send-keys", "-t", p.Target(), "-l", "--", line); err != nil {
			return nil, err
		}
	}
	if _, err := d.Cmd.Output("tmux", "send-keys", "-t", p.Target(), "Enter"); err != nil {
		return nil, err
	}
	return map[string]bool{"sent": true}, nil
}
