// Package approve reads Claude Code permission prompts from a tmux pane and decides which are safe to
// answer for the user. It never sends anything unless the prompt parses with confidence AND is the live
// prompt at the bottom of the visible pane.
package approve

import (
	"regexp"
	"strings"
)

// Prompt is a parsed permission question.
type Prompt struct {
	Tool     string   // e.g. "Bash command", "Edit file"
	Command  string   // everything the box shows under the title (all lines, joined with \n)
	Question string   // e.g. "Do you want to proceed?"
	Options  []string // option texts without numbers; Options[0] starts with "Yes"
	YesKey   string   // key that selects the first option
}

var (
	borders  = strings.NewReplacer("│", "", "╭", "", "╮", "", "╰", "", "╯", "", "─", "")
	question = regexp.MustCompile(`(?i)^(do you want to|would you like to)\b.*\?$`)
	option   = regexp.MustCompile(`^(?:[❯>]\s*)?(\d+)\.\s+(.+)$`)
	hint     = regexp.MustCompile(`(?i)\b(esc|tab|ctrl|shift)\b`)
)

func clean(s string) string { return strings.TrimSpace(borders.Replace(s)) }

// Parse reads the visible pane text. ok is true only when the LAST question on screen is followed by
// at least two numbered options (the first starting with "Yes"), nothing but the box border, blank lines
// and at most two key-hint lines follow it, and the question sits inside a drawn box. Anything else
// (stale prompts, different wording, no box) fails safe.
func Parse(text string) (Prompt, bool) {
	raw := strings.Split(text, "\n")
	lines := make([]string, len(raw))
	for i, l := range raw {
		lines[i] = clean(l)
	}
	q := -1
	for i := len(lines) - 1; i >= 0; i-- {
		if question.MatchString(lines[i]) {
			q = i
			break
		}
	}
	if q < 0 {
		return Prompt{}, false
	}
	var opts []string
	i := q + 1
	for ; i < len(lines); i++ {
		if lines[i] == "" && len(opts) == 0 {
			continue
		}
		m := option.FindStringSubmatch(lines[i])
		if m == nil {
			break
		}
		opts = append(opts, m[2])
	}
	if len(opts) < 2 || !strings.HasPrefix(opts[0], "Yes") {
		return Prompt{}, false
	}
	hints := 0
	for ; i < len(raw); i++ {
		if lines[i] == "" {
			continue
		}
		if hint.MatchString(lines[i]) && len(lines[i]) < 120 && hints < 2 {
			hints++
			continue
		}
		return Prompt{}, false // something else is below the options: this prompt is not the live one
	}
	top := -1
	for j := q - 1; j >= 0 && j >= q-40; j-- {
		if strings.ContainsRune(raw[j], '╭') {
			top = j
			break
		}
		if strings.ContainsRune(raw[j], '╰') { // another box ended above: ours has no top border
			return Prompt{}, false
		}
	}
	if top < 0 {
		return Prompt{}, false
	}
	var block []string
	for j := top + 1; j < q; j++ {
		if lines[j] != "" {
			block = append(block, lines[j])
		}
	}
	if len(block) < 2 {
		return Prompt{}, false
	}
	return Prompt{Tool: block[0], Command: strings.Join(block[1:], "\n"), Question: lines[q], Options: opts, YesKey: "1"}, true
}
