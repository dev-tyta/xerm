package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"

	"xerm/internal/approve"
	"xerm/internal/session"
)

type approveItem struct {
	SID     string `json:"sid"`
	Project string `json:"project"`
	Tool    string `json:"tool"`
	Command string `json:"command"`
	Class   string `json:"class"`
	Reason  string `json:"reason,omitempty"`
}

// approveBulkOp lists the permission prompts that are on screen right now across managed agents (with the
// safety class of each), and stores the on/off switch for "approve all". It never sends a key.
func (d *Daemon) approveBulkOp(op string, raw json.RawMessage) (any, error) {
	if d.Approvals == nil {
		return nil, errors.New("approvals not configured")
	}
	if op == "approve.setting" {
		var a struct {
			Bulk bool `json:"bulk"`
		}
		if json.Unmarshal(raw, &a) != nil {
			return nil, errors.New("bad arguments")
		}
		d.Approvals.SetBulk(a.Bulk)
		if d.ApproveSettingsPath != "" {
			if err := os.MkdirAll(filepath.Dir(d.ApproveSettingsPath), 0o700); err == nil {
				b, _ := json.Marshal(map[string]bool{"bulk": a.Bulk})
				_ = os.WriteFile(d.ApproveSettingsPath, b, 0o600)
			}
		}
		return map[string]bool{"bulk_enabled": a.Bulk}, nil
	}
	items := []approveItem{}
	panes := d.paneMap()
	for _, v := range d.views() {
		p, ok := panes[v.SID]
		if !ok || v.Status != session.Waiting {
			continue
		}
		in, err := d.Approvals.Inspect(p.Target(), v.CWD)
		if err != nil || !in.OK {
			continue
		}
		items = append(items, approveItem{v.SID, v.Project, in.Prompt.Tool, in.Prompt.Command, in.Class.String(), in.Reason})
	}
	return map[string]any{"bulk_enabled": d.Approvals.BulkAllowed(), "items": items}, nil
}

// LoadApproveSettings restores the approve-all switch saved by approve.setting.
func LoadApproveSettings(path string, e *approve.Engine) {
	if b, err := os.ReadFile(path); err == nil {
		var s struct {
			Bulk bool `json:"bulk"`
		}
		if json.Unmarshal(b, &s) == nil {
			e.SetBulk(s.Bulk)
		}
	}
}
