package approve

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// Class says whether a prompt may be covered by "approve all".
type Class int

const (
	Normal Class = iota
	// Destructive prompts always need their own individual confirmation.
	Destructive
)

func (c Class) String() string {
	if c == Destructive {
		return "destructive"
	}
	return "normal"
}

var interp = `(sh|bash|zsh|dash|ksh|fish|python[0-9.]*|perl|ruby|node|php)`

var destructive = []struct {
	re  *regexp.Regexp
	why string
}{
	{regexp.MustCompile(`(?i)\brm\b[^\n;|&]*\s(-[a-z]*[rf][a-z]*|--recursive|--force)\b`), "recursive or forced delete"},
	{regexp.MustCompile(`(?i)\bfind\b[^\n]*(-delete|-exec\s+rm)`), "find that deletes"},
	{regexp.MustCompile(`(?i)\bgit\s+push\b[^\n]*(\s--force\b|\s-f\b|--force-with-lease|\s\+\S|--delete|\s:\S)`), "force or destructive push"},
	{regexp.MustCompile(`(?i)\bgit\s+(reset\s+--hard|clean\b|branch\s+(-D|--delete\s+--force)|checkout\s+(--\s+)?\.|restore\s+\.)`), "discards git work"},
	{regexp.MustCompile(`(?i)\b(drop|truncate)\s+(table|database|schema)\b`), "drops database objects"},
	{regexp.MustCompile(`(?i)\bdelete\s+from\s+\w+\s*(;|$)`), "deletes every row"},
	{regexp.MustCompile(`(^|[^\w/.-])(sudo|doas|pkexec|su)\b|/(sudo|doas|pkexec)\b`), "runs as root"},
	{regexp.MustCompile(`(?i)\bdd\s+if=|\bmkfs|\bwipefs|\bshred\b`), "raw disk write"},
	{regexp.MustCompile(`(?i)\b(chmod|chown|chgrp)\b[^\n;|&]*\s-[a-z]*R|\bchmod\s+[0-7]*777\b`), "recursive or wide permission change"},
	{regexp.MustCompile(`(?i)\b(curl|wget)\b[^\n]*(\|\s*(sudo\s+)?` + interp + `\b|<\(|\$\()`), "runs a download as code"},
	{regexp.MustCompile(`(?i)\b` + interp + `\s+(-c\s+)?["']?(<\(|\$\()\s*(curl|wget)`), "runs a download as code"},
	{regexp.MustCompile(`>\s*/dev/(sd|nvme|disk|mmcblk)`), "writes to a disk device"},
	{regexp.MustCompile(`>>?\s*(~|\$HOME|\$\{HOME\}|/home/[^/\s]+|/root)/\.`), "overwrites a dotfile"},
	{regexp.MustCompile(`(?i)\btruncate\s+-s`), "truncates a file"},
}

// bulkTools are the only prompts "approve all" may ever cover.
var bulkTools = []string{"bash", "edit", "create", "write", "read"}

func knownTool(tool string) bool {
	t := strings.ToLower(tool)
	for _, k := range bulkTools {
		if strings.Contains(t, k) {
			return true
		}
	}
	return false
}

// Classify decides whether p is covered by bulk approval. project is the agent's working directory.
func Classify(p Prompt, project string) (Class, string) {
	if !knownTool(p.Tool) {
		return Destructive, "unrecognised tool: approve it yourself"
	}
	tool := strings.ToLower(p.Tool)
	if strings.Contains(tool, "edit") || strings.Contains(tool, "create") || strings.Contains(tool, "write") {
		path := strings.TrimSpace(strings.SplitN(p.Command, "\n", 2)[0])
		if outside(path, project) {
			return Destructive, "writes outside the project"
		}
	}
	for _, d := range destructive {
		if d.re.MatchString(p.Command) {
			return Destructive, d.why
		}
	}
	return Normal, ""
}

// outside reports whether a file path escapes the project (or cannot be shown to stay inside it).
func outside(path, project string) bool {
	if path == "" || project == "" {
		return true
	}
	if strings.HasPrefix(path, "~") || strings.Contains(path, "$") {
		return true
	}
	if !filepath.IsAbs(path) {
		path = filepath.Join(project, path)
	}
	path = filepath.Clean(path)
	return !(within(path, project) || within(path, os.TempDir()))
}

func within(path, dir string) bool {
	rel, err := filepath.Rel(dir, path)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, "../")
}
