// Package handoff builds a handoff document: everything a fresh session needs to continue an agent's
// work. It is deterministic and uses no model.
package handoff

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"xerm/internal/session"
)

// GitInfo is read-only repository state at the project directory.
type GitInfo struct {
	Branch string
	Dirty  []string // `git status --porcelain` lines
}

// Git reads the branch and dirty files of dir; any failure yields an empty GitInfo.
func Git(dir string) GitInfo {
	run := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", dir}, args...)...).Output()
		if err != nil {
			return ""
		}
		return strings.TrimSpace(string(out))
	}
	g := GitInfo{Branch: run("rev-parse", "--abbrev-ref", "HEAD")}
	if s := run("status", "--porcelain"); s != "" {
		g.Dirty = strings.Split(s, "\n")
	}
	return g
}

// Build renders the handoff Markdown for v.
func Build(v session.View, g GitInfo, now time.Time) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# Handoff: %s (%s)\n\n", v.Project, now.Format("2006-01-02 15:04"))

	var done, doing, next []string
	for _, t := range v.Tasks {
		switch t.Status {
		case "completed":
			done = append(done, t.Subject)
		case "in_progress":
			doing = append(doing, t.Subject)
		default:
			next = append(next, t.Subject)
		}
	}
	b.WriteString("## Where we are\n")
	if len(v.Tasks) > 0 {
		fmt.Fprintf(&b, "Plan %d of %d done. ", len(done), len(v.Tasks))
	} else {
		b.WriteString("(no plan recorded) ")
	}
	switch {
	case v.Now != nil && v.Now.Summary != "":
		fmt.Fprintf(&b, "Last action: %s.", v.Now.Summary)
	case v.Text != "":
		fmt.Fprintf(&b, "Last message: %s", firstLine(v.Text))
	}
	branch := g.Branch
	if branch == "" {
		branch = v.Branch
	}
	if branch != "" {
		fmt.Fprintf(&b, " Branch: %s.", branch)
	}
	b.WriteString("\n\n")

	section(&b, "Done", done, "(nothing completed yet)", false)
	section(&b, "In progress", doing, "(none recorded)", false)
	section(&b, "Next", next, "(none recorded)", true)

	fmt.Fprintf(&b, "## Files changed (%d)\n", len(v.Files))
	for i, f := range v.Files {
		if i == 20 {
			fmt.Fprintf(&b, "- … %d more\n", len(v.Files)-20)
			break
		}
		fmt.Fprintf(&b, "- %s\n", f)
	}
	if len(g.Dirty) > 0 {
		b.WriteString("\nUncommitted in git:\n")
		for _, d := range g.Dirty {
			fmt.Fprintf(&b, "- %s\n", strings.TrimSpace(d))
		}
	}
	b.WriteString("\n")

	b.WriteString("## Open questions\n")
	qs := questions(v.Text)
	if len(qs) == 0 {
		b.WriteString("- (none recorded)\n")
	}
	for _, q := range qs {
		fmt.Fprintf(&b, "- %s\n", q)
	}

	b.WriteString("\n## Resume\n")
	b.WriteString(v.ResumeCmd + "\n")
	return b.String()
}

func section(b *strings.Builder, title string, items []string, empty string, numbered bool) {
	fmt.Fprintf(b, "## %s\n", title)
	if len(items) == 0 {
		fmt.Fprintf(b, "- %s\n\n", empty)
		return
	}
	for i, it := range items {
		if numbered {
			fmt.Fprintf(b, "%d. %s\n", i+1, it)
		} else {
			fmt.Fprintf(b, "- %s\n", it)
		}
	}
	b.WriteString("\n")
}

func firstLine(s string) string {
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if r := []rune(s); len(r) > 160 {
		s = string(r[:160])
	}
	return s
}

// questions returns the lines of the agent's last message that end with a question mark.
func questions(text string) []string {
	var out []string
	for _, l := range strings.Split(text, "\n") {
		if l = strings.TrimSpace(l); strings.HasSuffix(l, "?") {
			out = append(out, l)
		}
	}
	return out
}

// Write stores content as dir/HANDOFF.md atomically, keeping any previous file as HANDOFF.md.prev.
func Write(dir, content string) (string, error) {
	path := filepath.Join(dir, "HANDOFF.md")
	if old, err := os.ReadFile(path); err == nil {
		if err := os.WriteFile(path+".prev", old, 0o644); err != nil {
			return "", err
		}
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, []byte(content), 0o644); err != nil {
		return "", err
	}
	return path, os.Rename(tmp, path)
}
