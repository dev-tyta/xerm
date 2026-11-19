// Package approve reads Claude Code permission prompts from a tmux pane and decides which are safe to
// answer for the user. It never sends anything unless the prompt parses with confidence.
package approve

import (
	"regexp"
	"strings"
)

// Prompt is a parsed permission question.
type Prompt struct {
	Tool     string   // e.g. "Bash command", "Edit file"
	Command  string   // the command or file path being approved
	Question string   // e.g. "Do you want to proceed?"
	Options  []string // option texts without numbers; Options[0] starts with "Yes"
	YesKey   string   // key that selects the first option
}

var (
	borders  = strings.NewReplacer("│", "", "╭", "", "╮", "", "╰", "", "╯", "", "─", "")
	question = regexp.MustCompile(`(?i)^(do you want to|would you like to)\b.*\?$`)
	option   = regexp.MustCompile(`^(?:[❯>]\s*)?(\d+)\.\s+(.+)$`)
)

func clean(s string) string { return strings.TrimSpace(borders.Replace(s)) }

// Parse finds the last permission prompt in the pane text. ok is false when the text does not contain
// a question followed by at least two numbered options whose first option is "Yes…".
func Parse(text string) (Prompt, bool) {
	raw := strings.Split(text, "\n")
	lines := make([]string, len(raw))
	for i, l := range raw {
		lines[i] = clean(l)
	}
	for q := len(lines) - 1; q >= 0; q-- {
		if !question.MatchString(lines[q]) {
			continue
		}
		var opts []string
		for i := q + 1; i < len(lines); i++ {
			if lines[i] == "" {
				if len(opts) == 0 {
					continue
				}
				break
			}
			m := option.FindStringSubmatch(lines[i])
			if m == nil {
				break
			}
			opts = append(opts, m[2])
		}
		if len(opts) < 2 || !strings.HasPrefix(opts[0], "Yes") {
			continue
		}
		p := Prompt{Question: lines[q], Options: opts, YesKey: "1"}
		p.Tool, p.Command = header(raw, lines, q)
		return p, true
	}
	return Prompt{}, false
}

// header returns the tool title and the command line of the box above the question.
func header(raw, lines []string, q int) (tool, command string) {
	start := q - 1
	for i := q - 1; i >= 0 && i >= q-14; i-- {
		start = i
		if strings.ContainsRune(raw[i], '╭') {
			start = i + 1
			break
		}
	}
	var block []string
	for i := start; i < q; i++ {
		if lines[i] != "" {
			block = append(block, lines[i])
		}
	}
	if len(block) > 0 {
		tool = block[0]
	}
	if len(block) > 1 {
		command = block[1]
	}
	return tool, command
}
