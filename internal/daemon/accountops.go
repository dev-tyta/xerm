package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"time"

	"xerm/internal/accounts"
	"xerm/internal/store"
	"xerm/internal/tasks"
)

// refreshAccountRoots points the transcript store at every account's projects folder.
func (d *Daemon) refreshAccountRoots() {
	if d.Accounts == nil {
		return
	}
	var roots []store.Root
	for _, a := range d.Accounts.List() {
		roots = append(roots, store.Root{Path: a.Dir + "/projects", Account: a.Name, ID: a.ID})
	}
	d.Store.SetRoots(roots)
}

// applyAccount decides which account a launch runs under and sets the task's folder and name.
//   - a resumed session keeps the account its transcript lives in (sticky) unless one is named explicitly;
//   - naming another account copies the transcript there so the session can continue under it;
//   - a running session is never touched: this only affects the process being started now.
func (d *Daemon) applyAccount(t *tasks.Task, id string) error {
	if d.Accounts == nil {
		return nil
	}
	if id == "" && t.Resume == "" { // a brand-new session starts under the account you switched to
		id = d.Accounts.Active()
	}
	var acct accounts.Account
	switch {
	case id != "":
		a, ok := d.Accounts.ByID(id)
		if !ok {
			return errors.New("unknown account")
		}
		acct = a
	case t.Resume != "":
		if _, root, ok := d.Store.TranscriptRoot(t.Resume); ok {
			acct, _ = d.Accounts.ByID(root.ID)
		}
	}
	if t.Resume != "" && acct.ID != "" {
		if src, root, ok := d.Store.TranscriptRoot(t.Resume); ok && root.ID != acct.ID {
			if err := accounts.CopyTranscript(src, acct.Dir); err != nil {
				return errors.New("could not copy the session to that account: " + err.Error())
			}
			d.Store.Forget(t.Resume)
		}
	}
	if acct.ID != "" && acct.ID != "default" {
		t.ConfigDir, t.Account = acct.Dir, acct.Name
	}
	return nil
}

func (d *Daemon) accountOp(op string, raw json.RawMessage) (any, error) {
	if d.Accounts == nil {
		return nil, errors.New("accounts are not enabled")
	}
	var a struct {
		ID   string `json:"id"`
		Name string `json:"name"`
	}
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &a)
	}
	switch op {
	case "accounts.list":
		views := d.views()
		out := []map[string]any{}
		for _, acct := range d.Accounts.List() {
			st := accounts.Check(acct, time.Now())
			n := 0
			for _, v := range views {
				if v.Account == acct.Name {
					n++
				}
			}
			out = append(out, map[string]any{"id": acct.ID, "name": acct.Name, "signed_in": st.SignedIn, "active": acct.ID == d.Accounts.Active(),
				"reason": st.Reason, "detail": st.Detail, "sessions": n})
		}
		return out, nil
	case "accounts.activate":
		acct, ok := d.Accounts.ByID(a.ID)
		if !ok {
			return nil, errors.New("unknown account")
		}
		if acct.ID != "default" && accounts.Check(acct, time.Now()).Reason == "not signed in" {
			return nil, errors.New("sign in to that account first")
		}
		return map[string]bool{"ok": true}, d.Accounts.SetActive(a.ID)
	case "accounts.rename":
		if err := d.Accounts.Rename(a.ID, a.Name); err != nil {
			return nil, err
		}
		d.refreshAccountRoots()
		return map[string]bool{"ok": true}, nil
	case "accounts.remove":
		if err := d.Accounts.Remove(a.ID); err != nil {
			return nil, err
		}
		d.refreshAccountRoots()
		return map[string]bool{"ok": true}, nil
	case "accounts.add":
		acct, err := d.Accounts.Add(a.Name)
		if err != nil {
			return nil, err
		}
		d.refreshAccountRoots()
		if d.TapInstaller != nil { // so this account reports its usage limit too
			_ = d.TapInstaller(acct.Dir)
		}
		return map[string]string{"id": acct.ID, "name": acct.Name}, nil
	case "accounts.login":
		acct, ok := d.Accounts.ByID(a.ID)
		if !ok || d.Starter == nil {
			return nil, errors.New("unknown account")
		}
		home, _ := os.UserHomeDir()
		t := tasks.Task{ID: "login", Title: "sign in", Project: home}
		if acct.ID != "default" {
			t.ConfigDir, t.Account = acct.Dir, acct.Name
		}
		d.startMu.Lock()
		defer d.startMu.Unlock()
		res, err := d.Starter.Launch(t)
		if err != nil {
			return nil, err
		}
		return map[string]string{"tmux": res.Tmux}, nil
	}
	return nil, errors.New("unknown op")
}
