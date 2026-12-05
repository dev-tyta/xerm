// Package accounts keeps a list of the user's own Claude accounts, each with its own Claude Code config
// folder (CLAUDE_CONFIG_DIR), and reports whether each is signed in. xerm never reads or stores tokens:
// it only checks that the credentials file exists and scans recent transcripts for "please log in" errors.
// Switching is manual and per session: a running session never changes account.
package accounts

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

// Account is one Claude login.
type Account struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Dir  string `json:"dir"` // CLAUDE_CONFIG_DIR
}

// Store persists the extra accounts; the default account (~/.claude) is always present.
type Store struct {
	Path string
	Home string
	mu   sync.Mutex
}

var slugRe = regexp.MustCompile(`[^a-z0-9]+`)
var slugOK = regexp.MustCompile(`^[a-z0-9]+(-[a-z0-9]+)*$`)
var nameOK = regexp.MustCompile(`^[A-Za-z0-9._-]{1,200}$`) // a folder or file name, never a path

func (s *Store) def() Account {
	name := "Default"
	if b, err := os.ReadFile(s.Path); err == nil {
		var f struct {
			DefaultName string `json:"default_name"`
		}
		if json.Unmarshal(b, &f) == nil && f.DefaultName != "" {
			name = f.DefaultName
		}
	}
	return Account{ID: "default", Name: name, Dir: filepath.Join(s.Home, ".claude")}
}

func (s *Store) rawActive() string {
	if b, err := os.ReadFile(s.Path); err == nil {
		var f struct {
			Active string `json:"active"`
		}
		if json.Unmarshal(b, &f) == nil {
			return f.Active
		}
	}
	return ""
}

// Active is the account new sessions start under unless one is chosen. Falls back to the default account
// (also when the remembered account was removed).
func (s *Store) Active() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.activeLocked()
}

func (s *Store) activeLocked() string {
	id := s.rawActive()
	for _, a := range s.loadExtra() {
		if a.ID == id {
			return id
		}
	}
	return "default"
}

// SetActive chooses the account new sessions use. Running sessions are never affected.
func (s *Store) SetActive(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if id != "default" {
		found := false
		for _, a := range s.loadExtra() {
			found = found || a.ID == id
		}
		if !found {
			return errors.New("unknown account")
		}
	}
	return s.saveActive(s.def().Name, s.loadExtra(), id)
}

func (s *Store) save(defName string, extra []Account) error {
	return s.saveActive(defName, extra, s.rawActive())
}

func (s *Store) saveActive(defName string, extra []Account, active string) error {
	if err := os.MkdirAll(filepath.Dir(s.Path), 0o700); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(map[string]any{"default_name": defName, "active": active, "accounts": extra}, "", "  ")
	tmp := s.Path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, s.Path)
}

func validName(name string) error {
	if name == "" || len(name) > 40 || strings.Contains(name, "..") {
		return errors.New("choose a short account name")
	}
	return nil
}

// Rename changes an account's display name (its folder and id stay).
func (s *Store) Rename(id, name string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	name = strings.TrimSpace(name)
	if err := validName(name); err != nil {
		return err
	}
	extra := s.loadExtra()
	def := s.def()
	for _, a := range append([]Account{def}, extra...) {
		if a.ID != id && strings.EqualFold(a.Name, name) {
			return errors.New("another account already uses that name")
		}
	}
	if id == "default" {
		return s.save(name, extra)
	}
	for i := range extra {
		if extra[i].ID == id {
			extra[i].Name = name
			return s.save(def.Name, extra)
		}
	}
	return errors.New("unknown account")
}

// Remove drops an added account from xerm. Its folder, login and transcripts are left untouched on disk.
func (s *Store) Remove(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if id == "default" {
		return errors.New("the default account cannot be removed")
	}
	extra := s.loadExtra()
	for i := range extra {
		if extra[i].ID == id {
			return s.save(s.def().Name, append(extra[:i:i], extra[i+1:]...))
		}
	}
	return errors.New("unknown account")
}

func (s *Store) loadExtra() []Account {
	b, err := os.ReadFile(s.Path)
	if err != nil {
		return nil
	}
	var f struct {
		Accounts []Account `json:"accounts"`
	}
	if json.Unmarshal(b, &f) != nil {
		return nil
	}
	var out []Account
	for _, a := range f.Accounts {
		// a hand-edited file must not point xerm outside the user's home
		if a.ID != "" && a.ID != "default" && strings.HasPrefix(a.Dir, s.Home+string(filepath.Separator)) && !strings.Contains(a.Dir, "..") {
			out = append(out, a)
		}
	}
	return out
}

// List returns the default account followed by the added ones.
func (s *Store) List() []Account {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]Account{s.def()}, s.loadExtra()...)
}

// ByID finds an account.
func (s *Store) ByID(id string) (Account, bool) {
	for _, a := range s.List() {
		if a.ID == id {
			return a, true
		}
	}
	return Account{}, false
}

// Add creates a new account with its own private config folder (~/.claude-<id>).
func (s *Store) Add(name string) (Account, error) {
	a, err := s.add(name)
	if err == nil {
		s.SyncShared() // the new login starts with the same skills and settings
	}
	return a, err
}

func (s *Store) add(name string) (Account, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	name = strings.TrimSpace(name)
	id := strings.Trim(slugRe.ReplaceAllString(strings.ToLower(name), "-"), "-")
	if !slugOK.MatchString(id) || len(name) > 40 || id == "default" || strings.Contains(name, "..") {
		return Account{}, errors.New("choose a short account name (letters and digits), not \"default\"")
	}
	extra := s.loadExtra()
	for _, a := range append([]Account{s.def()}, extra...) {
		if a.ID == id || strings.EqualFold(a.Name, name) {
			return Account{}, errors.New("an account with that name already exists")
		}
	}
	a := Account{ID: id, Name: name, Dir: filepath.Join(s.Home, ".claude-"+id)}
	if err := os.MkdirAll(a.Dir, 0o700); err != nil {
		return Account{}, err
	}
	extra = append(extra, a)
	return a, s.save(s.def().Name, extra)
}

// Status says whether an account looks signed in.
type Status struct {
	SignedIn bool   `json:"signed_in"`
	Reason   string `json:"reason,omitempty"` // "not signed in" | "sign in again"
	Detail   string `json:"detail,omitempty"`
}

var authErr = regexp.MustCompile(`(?i)please run /login|invalid api key|oauth token (has )?(expired|revoked)|authentication_error`)

// Check inspects an account without exposing any secret.
func Check(a Account, now time.Time) Status {
	b, err := os.ReadFile(filepath.Join(a.Dir, ".credentials.json"))
	if err != nil {
		return Status{Reason: "not signed in"}
	}
	var c struct {
		O struct {
			Access  string `json:"accessToken"`
			Refresh string `json:"refreshToken"`
		} `json:"claudeAiOauth"`
	}
	if json.Unmarshal(b, &c) != nil || (c.O.Access == "" && c.O.Refresh == "") {
		return Status{Reason: "not signed in"}
	}
	if recentAuthError(a.Dir, now) {
		return Status{Reason: "sign in again", Detail: "Claude reported a login problem in the last day"}
	}
	return Status{SignedIn: true}
}

// recentAuthError looks at the tail of the newest transcript for a login error within the last 24 hours.
func recentAuthError(dir string, now time.Time) bool {
	paths, _ := filepath.Glob(filepath.Join(dir, "projects", "*", "*.jsonl"))
	var newest string
	var mt time.Time
	for _, p := range paths {
		if fi, err := os.Stat(p); err == nil && fi.ModTime().After(mt) {
			newest, mt = p, fi.ModTime()
		}
	}
	if newest == "" {
		return false
	}
	f, err := os.Open(newest)
	if err != nil {
		return false
	}
	defer f.Close()
	fi, _ := f.Stat()
	start := fi.Size() - 64<<10
	if start < 0 {
		start = 0
	}
	buf := make([]byte, fi.Size()-start)
	n, _ := f.ReadAt(buf, start)
	sc := bufio.NewScanner(strings.NewReader(string(buf[:n])))
	sc.Buffer(make([]byte, 64<<10), 4<<20)
	for sc.Scan() {
		line := sc.Text()
		if !authErr.MatchString(line) {
			continue
		}
		var r struct {
			TS    string `json:"timestamp"`
			IsErr bool   `json:"isApiErrorMessage"`
			Error string `json:"error"`
		}
		// only a genuine API error record counts, never ordinary text that mentions a login message
		if json.Unmarshal([]byte(line), &r) == nil && (r.IsErr || r.Error == "authentication_failed") {
			if t, err := time.Parse(time.RFC3339, r.TS); err == nil && now.Sub(t) < 24*time.Hour && now.After(t) {
				return true
			}
		}
	}
	return false
}

// CopyTranscript copies a session transcript into another account's projects folder (same project
// sub-folder, same file name) so the session can be continued under that account. A copy that is already
// there is kept when it is newer (it has later turns); an older one is replaced after saving a backup.
func CopyTranscript(srcPath, dstConfigDir string) error {
	proj := filepath.Base(filepath.Dir(srcPath))
	if !strings.HasSuffix(srcPath, ".jsonl") || !nameOK.MatchString(proj) || !nameOK.MatchString(filepath.Base(srcPath)) || strings.Contains(dstConfigDir, "..") {
		return errors.New("not a transcript path")
	}
	dst := filepath.Join(dstConfigDir, "projects", proj, filepath.Base(srcPath))
	si, err := os.Stat(srcPath)
	if err != nil {
		return err
	}
	if di, err := os.Stat(dst); err == nil {
		if !si.ModTime().After(di.ModTime()) {
			return nil
		}
		if err := os.Rename(dst, fmt.Sprintf("%s.bak-xerm-%d", dst, time.Now().Unix())); err != nil {
			return err
		}
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o700); err != nil {
		return err
	}
	in, err := os.Open(srcPath)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		os.Remove(dst)
		return err
	}
	return out.Close()
}

// Profile is who an account is signed in as, read from the account's own Claude settings file.
type Profile struct {
	Name  string `json:"name"`
	Email string `json:"email"`
	Plan  string `json:"plan"`
}

// Profile reads the signed-in person's display name, email and plan (never a token). The default account's
// file sits beside its folder (~/.claude.json); others keep theirs inside the folder.
func (s *Store) Profile(a Account) Profile {
	path := filepath.Join(a.Dir, ".claude.json")
	if a.ID == "default" {
		path = filepath.Join(s.Home, ".claude.json")
	}
	var cj struct {
		OAuth struct {
			Email   string `json:"emailAddress"`
			Name    string `json:"displayName"`
			Billing string `json:"billingType"`
		} `json:"oauthAccount"`
	}
	b, err := os.ReadFile(path)
	if err != nil || json.Unmarshal(b, &cj) != nil {
		return Profile{}
	}
	plan := map[string]string{"stripe_subscription": "Subscription", "apple_subscription": "Subscription", "google_subscription": "Subscription"}[cj.OAuth.Billing]
	if plan == "" && cj.OAuth.Billing != "" {
		plan = strings.ReplaceAll(cj.OAuth.Billing, "_", " ")
	}
	return Profile{Name: cj.OAuth.Name, Email: cj.OAuth.Email, Plan: plan}
}
