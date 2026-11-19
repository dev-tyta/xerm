package approve

import (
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

var destructive = []struct {
	re  *regexp.Regexp
	why string
}{
	{regexp.MustCompile(`(?i)\brm\s+(-[a-z]*[rf][a-z]*|--recursive|--force)\b`), "recursive or forced delete"},
	{regexp.MustCompile(`(?i)\bgit\s+push\b.*(\s--force\b|\s-f\b|--force-with-lease)`), "force push"},
	{regexp.MustCompile(`(?i)\bgit\s+reset\s+--hard`), "hard reset"},
	{regexp.MustCompile(`(?i)\bdrop\s+(table|database|schema)\b`), "drops database objects"},
	{regexp.MustCompile(`(?i)(^|[;&|\s])sudo\b`), "runs as root"},
	{regexp.MustCompile(`(?i)\bdd\s+if=`), "raw disk write"},
	{regexp.MustCompile(`(?i)\bmkfs`), "formats a disk"},
	{regexp.MustCompile(`(?i)\bchmod\s+-R`), "recursive permission change"},
	{regexp.MustCompile(`(?i)\b(curl|wget)\b[^|]*\|\s*(sh|bash)\b`), "pipes a download into a shell"},
	{regexp.MustCompile(`>\s*/dev/(sd|nvme|disk)`), "writes to a disk device"},
}

// Classify decides whether p is covered by bulk approval. project is the agent's working directory.
func Classify(p Prompt, project string) (Class, string) {
	tool := strings.ToLower(p.Tool)
	if strings.Contains(tool, "edit") || strings.Contains(tool, "create") || strings.Contains(tool, "write") {
		path := p.Command
		if filepath.IsAbs(path) && project != "" && !within(path, project) && !within(path, "/tmp") {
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

func within(path, dir string) bool {
	rel, err := filepath.Rel(dir, path)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, "../")
}
