package daemon

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"xerm/internal/convo"
	"xerm/internal/handoff"
	"xerm/internal/launcher"
	"xerm/internal/session"
	"xerm/internal/style"
	"xerm/internal/tasks"
)

// switchRecord remembers what a project looked like when its work was handed to OpenCode, so that the work
// OpenCode did can be shown to Claude, and only that work.
type switchRecord struct {
	SID   string `json:"sid"`
	CWD   string `json:"cwd"`
	Base  string `json:"base"` // a git commit holding the working tree at hand-off time
	Model string `json:"model"`
	Tmux  string `json:"tmux"`
	At    int64  `json:"at"`
}

var sidOK = regexp.MustCompile(`^[0-9a-fA-F-]{8,64}$`)

func (d *Daemon) switchDir() string {
	if d.ReapPath == "" {
		return ""
	}
	return filepath.Join(filepath.Dir(d.ReapPath), "switches")
}

func git(dir string, args ...string) string {
	out, err := exec.Command("git", append([]string{"-C", dir}, args...)...).Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}

// snapshot returns a commit id for the project's current state (a stash commit when there are uncommitted
// changes; it is only an object, the working tree and the stash list are left alone), or HEAD when clean.
func snapshot(dir string) string {
	if s := git(dir, "stash", "create"); s != "" {
		return s
	}
	return git(dir, "rev-parse", "HEAD")
}

const continueBrief = `You are continuing work that another coding agent (Claude Code) started and had to stop because its usage limit ran out. The conversation history is NOT available to you: the handoff below is everything known. Continue the task from where it stopped. Work in small steps, run the project's tests after each change, do not rewrite things that already work, and finish by stating plainly what you changed and what is still undone. If something in the handoff is unclear, say so instead of guessing.

`

// agentSwitch hands a Claude session's work to OpenCode with a free model.
func (d *Daemon) agentSwitch(raw json.RawMessage) (any, error) {
	if d.Starter == nil || d.switchDir() == "" {
		return nil, errors.New("switching is not configured")
	}
	var a struct {
		SID   string `json:"sid"`
		Model string `json:"model"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.SID == "" {
		return nil, errors.New("no session was given")
	}
	if !sidOK.MatchString(a.SID) {
		return nil, errors.New("this is a terminal with no conversation yet (or a session xerm only watches), so there is nothing to hand over; send it a first message, then try again")
	}
	var v session.View
	found := false
	for _, x := range d.views() {
		if x.SID == a.SID {
			v, found = x, true
		}
	}
	if !found || v.Agent != "claude" || !filepath.IsAbs(v.CWD) {
		return nil, errors.New("this session is not a Claude conversation xerm knows (it may have ended long ago); resume it first")
	}
	model := a.Model
	if model == "" {
		model = launcher.DefaultOpenCodeModel
	}
	brief := styleLine() + continueBrief + d.conversationTail(v) + handoff.Build(v, handoff.Git(v.CWD), time.Now())
	t := tasks.Task{ID: "adhoc", Title: "continue " + v.Project, Prompt: brief, Project: v.CWD, Agent: "opencode", Model: model}
	if err := t.Validate(); err != nil {
		return nil, err
	}
	rec := switchRecord{SID: v.SID, CWD: v.CWD, Base: snapshot(v.CWD), Model: model, At: time.Now().Unix()}
	d.startMu.Lock()
	res, err := d.Starter.Launch(t)
	d.startMu.Unlock()
	if err != nil {
		return nil, err
	}
	rec.Tmux = res.Tmux
	if err := os.MkdirAll(d.switchDir(), 0o700); err != nil {
		return nil, err
	}
	b, _ := json.Marshal(rec)
	if err := os.WriteFile(filepath.Join(d.switchDir(), v.SID+".json"), b, 0o600); err != nil {
		return nil, err
	}
	return map[string]string{"tmux": res.Tmux, "model": model, "base": rec.Base}, nil
}

const reviewBrief = `Your usage limit came back. While it was out, a free model (%s, run through OpenCode) continued this session's work, so you did not see what it did. Review it before anything else:
1. Read the changes below and the files they touch. Do not trust them: the model was weaker than you.
2. Run the project's tests and linters. Fix what fails and any mistake or half-finished change you find, in the same style as the rest of the code.
3. Reply with a short report: what was correct, what you fixed, what is still open.

`

// agentReturn brings the session back to Claude: it resumes the original conversation (so nothing is
// lost) and asks Claude to review and correct what the free model changed since the hand-over.
func (d *Daemon) agentReturn(raw json.RawMessage) (any, error) {
	if d.Starter == nil || d.switchDir() == "" {
		return nil, errors.New("switching is not configured")
	}
	var a struct {
		SID     string `json:"sid"`
		Account string `json:"account"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || !sidOK.MatchString(a.SID) {
		return nil, errors.New("no valid session was given")
	}
	b, err := os.ReadFile(filepath.Join(d.switchDir(), a.SID+".json"))
	if err != nil {
		return nil, errors.New("this session was not handed to OpenCode")
	}
	var rec switchRecord
	if json.Unmarshal(b, &rec) != nil || !filepath.IsAbs(rec.CWD) {
		return nil, errors.New("the hand-over record is unreadable")
	}
	t := tasks.Task{ID: "adhoc", Title: "review " + filepath.Base(rec.CWD), Project: rec.CWD, Resume: rec.SID,
		Prompt: fmt.Sprintf(reviewBrief, rec.Model) + changesSince(rec)}
	if err := t.Validate(); err != nil {
		return nil, err
	}
	if err := d.applyAccount(&t, a.Account); err != nil {
		return nil, err
	}
	d.startMu.Lock()
	res, err := d.Starter.Launch(t)
	d.startMu.Unlock()
	if err != nil {
		return nil, err
	}
	_ = os.Remove(filepath.Join(d.switchDir(), a.SID+".json"))
	return map[string]string{"tmux": res.Tmux, "opencode_tmux": rec.Tmux}, nil
}

// changesSince describes what changed in the project since the hand-over: a summary, new files, and the
// patch (cut to a size Claude can take in at once).
func changesSince(r switchRecord) string {
	var b strings.Builder
	stat := git(r.CWD, "diff", "--stat", r.Base)
	untracked := git(r.CWD, "ls-files", "--others", "--exclude-standard")
	if stat == "" && untracked == "" {
		return "## Changes\nNo file changes were made since the hand-over.\n"
	}
	b.WriteString("## Changes since the hand-over\n```\n" + stat + "\n```\n")
	if untracked != "" {
		b.WriteString("\nNew files (not yet in git):\n" + untracked + "\n")
	}
	patch := git(r.CWD, "diff", r.Base)
	const max = 40 << 10
	if len(patch) > max {
		patch = patch[:max] + "\n... (patch cut; read the files for the rest)"
	}
	b.WriteString("\n## Patch\n```diff\n" + patch + "\n```\n")
	return b.String()
}

// conversationTail is the part of the conversation OpenCode needs to carry on: what was asked most recently,
// the last few exchanges, and how the last answer ended. It is cut to a size a small model can use.
func (d *Daemon) conversationTail(v session.View) string {
	var b strings.Builder
	b.WriteString("## The task\n")
	b.WriteString(clip(v.Prompt, 3000) + "\n\n")
	if p, _, ok := d.Store.TranscriptPath(v.SID); ok {
		if th, err := convo.LoadCap(p, 8, 0, 2<<20); err == nil && len(th.Turns) > 0 {
			b.WriteString("## Recent conversation (oldest first)\n")
			for _, t := range th.Turns {
				who := "You asked"
				if t.Role == "assistant" {
					who = "Claude answered"
				}
				fmt.Fprintf(&b, "**%s:** %s\n\n", who, clip(t.Text, 1500))
			}
		}
	}
	if v.Text != "" {
		b.WriteString("## Claude's last message\n" + clip(v.Text, 2500) + "\n\n")
	}
	return b.String()
}

func clip(s string, n int) string {
	s = strings.TrimSpace(s)
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

// switchList is the ids of the Claude sessions whose work is currently with OpenCode.
func (d *Daemon) switchList() []string {
	out := []string{}
	if d.switchDir() == "" {
		return out
	}
	m, _ := filepath.Glob(filepath.Join(d.switchDir(), "*.json"))
	for _, p := range m {
		out = append(out, strings.TrimSuffix(filepath.Base(p), ".json"))
	}
	return out
}

// styleLine repeats the standing caveman/ponytail style for OpenCode (it has no system-prompt flag; the skills
// are shared, but a model follows a rule it is told in the first message).
func styleLine() string {
	if a := style.Apply(nil); len(a) == 2 {
		return a[1] + "\n\n"
	}
	return ""
}

// agentRestart replaces a session that has no conversation yet (a fresh terminal waiting at its first screen,
// or a pane that was never given a message) with another agent in the same folder. Nothing is lost: there is
// nothing to lose, which is why a session with a conversation is refused (use hand-over for those).
func (d *Daemon) agentRestart(raw json.RawMessage) (any, error) {
	var a struct {
		SID   string `json:"sid"`
		Agent string `json:"agent"`
		Model string `json:"model"`
	}
	if err := json.Unmarshal(raw, &a); err != nil || a.SID == "" || (a.Agent != "claude" && a.Agent != "opencode") {
		return nil, errors.New("a session and an agent (claude or opencode) are required")
	}
	var v session.View
	found := false
	for _, x := range d.views() {
		if x.SID == a.SID {
			v, found = x, true
		}
	}
	if !found || !v.Live {
		return nil, errors.New("this session is not running")
	}
	if !isEmptySession(v) {
		return nil, errors.New("this session already has a conversation; use Continue free or Back to Claude to move it")
	}
	if !filepath.IsAbs(v.CWD) {
		return nil, errors.New("this session has no project folder")
	}
	if _, err := d.closeSession(a.SID, true, "replaced"); err != nil {
		return nil, err
	}
	return d.agentStart(mustJSON(map[string]string{"project": v.CWD, "agent": a.Agent, "model": a.Model}))
}

// isEmptySession reports a running session that has had no conversation (xerm's own placeholder lines).
func isEmptySession(v session.View) bool {
	return strings.HasPrefix(v.SID, "pane:") || strings.HasPrefix(v.Title, "No transcript yet") || strings.HasPrefix(v.Title, "Not started")
}

func mustJSON(v any) json.RawMessage { b, _ := json.Marshal(v); return b }
