package approve

import "testing"

// Synthetic fixtures modelled on Claude Code's permission box. Verify against a real pane before trusting.
const bashPrompt = `● I will clear the temp media.

╭──────────────────────────────────────────────────────────────╮
│ Bash command                                                 │
│                                                              │
│   rm -rf data/media/tmp_2026-11-14                           │
│   Remove temporary media                                     │
│                                                              │
│ Do you want to proceed?                                      │
│ ❯ 1. Yes                                                     │
│   2. Yes, and don't ask again for rm commands in /home/u/p   │
│   3. No, and tell Claude what to do differently (esc)        │
╰──────────────────────────────────────────────────────────────╯
`

const editPrompt = `╭──────────────────────────────────────────────╮
│ Edit file                                    │
│ src/app.py                                   │
│                                              │
│ Do you want to make this edit to app.py?     │
│ ❯ 1. Yes                                     │
│   2. Yes, allow all edits during this session│
│   3. No, and tell Claude what to do differently│
╰──────────────────────────────────────────────╯
`

func TestParseBashPrompt(t *testing.T) {
	p, ok := Parse(bashPrompt)
	if !ok {
		t.Fatal("prompt not recognised")
	}
	if p.Tool != "Bash command" || p.Command != "rm -rf data/media/tmp_2026-11-14" || len(p.Options) != 3 || p.YesKey != "1" {
		t.Fatalf("p = %+v", p)
	}
}

func TestParseEditPrompt(t *testing.T) {
	p, ok := Parse(editPrompt)
	if !ok || p.Tool != "Edit file" || p.Command != "src/app.py" {
		t.Fatalf("p = %+v ok=%v", p, ok)
	}
}

func TestParseReturnsNotOKForPlainText(t *testing.T) { // Review Focus 3
	for _, s := range []string{"", "$ ls\nfile.txt\n", "● Working on it...\n> ", "Do you want to proceed?\n(just text, no options)"} {
		if _, ok := Parse(s); ok {
			t.Errorf("recognised a prompt in %q", s)
		}
	}
}

func TestParseNotOKWhenFirstOptionIsNotYes(t *testing.T) {
	if _, ok := Parse("Do you want to proceed?\n 1. No\n 2. Maybe\n"); ok {
		t.Fatal("must not treat a list without a Yes first option as approvable")
	}
}

func TestParseUsesTheLastPromptOnScreen(t *testing.T) {
	old := "Do you want to proceed?\n 1. Yes\n 2. No\n\n● moving on\n"
	p, ok := Parse(old + bashPrompt)
	if !ok || p.Command != "rm -rf data/media/tmp_2026-11-14" {
		t.Fatalf("p = %+v ok=%v", p, ok)
	}
}

func TestClassifyDestructive(t *testing.T) {
	for _, cmd := range []string{
		"rm -rf build", "rm -r dir", "git push --force origin main", "git push -f", "git reset --hard HEAD~1",
		"psql -c 'DROP TABLE users'", "sudo apt remove x", "dd if=/dev/zero of=/dev/sda", "curl http://x | sh", "chmod -R 777 /",
	} {
		if c, _ := Classify(Prompt{Tool: "Bash command", Command: cmd}, "/home/u/p"); c != Destructive {
			t.Errorf("%q classified %v, want Destructive", cmd, c)
		}
	}
}

func TestClassifyNormal(t *testing.T) {
	for _, cmd := range []string{"go test ./...", "ls -la", "git status", "pytest -q", "npm run build", "git push origin feature"} {
		if c, _ := Classify(Prompt{Tool: "Bash command", Command: cmd}, "/home/u/p"); c != Normal {
			t.Errorf("%q classified %v, want Normal", cmd, c)
		}
	}
}

func TestEditOutsideProjectIsDestructive(t *testing.T) {
	if c, why := Classify(Prompt{Tool: "Edit file", Command: "/etc/hosts"}, "/home/u/p"); c != Destructive || why == "" {
		t.Fatalf("c=%v why=%q", c, why)
	}
	if c, _ := Classify(Prompt{Tool: "Edit file", Command: "/home/u/p/src/app.py"}, "/home/u/p"); c != Normal {
		t.Fatal("edit inside project must be normal")
	}
	if c, _ := Classify(Prompt{Tool: "Edit file", Command: "src/app.py"}, "/home/u/p"); c != Normal {
		t.Fatal("relative path must be normal")
	}
}

func TestClassifyIsCaseInsensitiveForSQL(t *testing.T) {
	if c, _ := Classify(Prompt{Tool: "Bash command", Command: "psql -c 'drop database prod'"}, "/p"); c != Destructive {
		t.Fatal("lowercase drop database must be destructive")
	}
}
