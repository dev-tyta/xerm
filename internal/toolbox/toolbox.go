// Package toolbox reports what the agent toolchain costs: hooks (runs, time, failures), MCP servers (where
// configured, running or not, memory) and skills (use counts). It only reads; nothing here changes
// Claude's settings.
package toolbox

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

// Hook is one hook command with what it cost in the scanned transcripts.
type Hook struct {
	Name     string `json:"name"`
	Event    string `json:"event"`
	Runs     int    `json:"runs"`
	TotalMS  int64  `json:"total_ms"`
	MaxMS    int64  `json:"max_ms"`
	Failed   int    `json:"failed"`
	Timeouts int    `json:"timeouts"`
	Flag     string `json:"flag,omitempty"`
	Source   string `json:"source,omitempty"` // where the hook is configured (settings or a plugin)
}

// Skill is a skill and how often agents invoked it.
type Skill struct {
	Name      string `json:"name"`
	Uses      int    `json:"uses"`
	LastUsed  int64  `json:"last_used,omitempty"` // unix seconds
	Installed bool   `json:"installed"`
	Source    string `json:"source,omitempty"`
}

// MCP is a configured MCP server. Only its name, kind, origin and memory are reported, never its
// arguments, environment or headers (they often hold tokens).
type MCP struct {
	Name    string `json:"name"`
	Kind    string `json:"kind"` // stdio | http | sse
	Source  string `json:"source"`
	Running bool   `json:"running"`
	RSSMB   int    `json:"rss_mb"`
}

const maxLine = 1 << 20

var scriptRe = regexp.MustCompile(`[\w.@-]+\.(?:sh|js|mjs|cjs|py|ts)\b`)

// hookName shortens a hook command to the script it runs (or its first words).
func hookName(cmd string) string {
	if m := scriptRe.FindAllString(cmd, -1); len(m) > 0 {
		return strings.Trim(m[len(m)-1], `"'`)
	}
	// no script name: show only the program, never its arguments (they can hold tokens)
	skip := map[string]bool{"[": true, "[[": true, "test": true, "if": true, "!": true, "env": true, "exec": true, "command": true}
	segs := regexp.MustCompile(`&&|\|\||;`).Split(cmd, -1)
	for i := len(segs) - 1; i >= 0 && len(segs) > 1 && strings.TrimSpace(segs[i]) == ""; i-- {
		segs = segs[:i]
	}
	cmd = segs[len(segs)-1] // the command that actually runs is the one after any guard
	for _, w := range strings.Fields(cmd) {
		w = strings.Trim(w, `"'`)
		if w == "" || skip[w] || strings.HasPrefix(w, "-") || strings.Contains(w, "=") {
			continue
		}
		return filepath.Base(w)
	}
	return "shell command"
}

// ScanTranscripts reads at most maxBytes from the end of each transcript and returns hook costs (costliest
// first) and skill use counts (most used first).
func ScanTranscripts(paths []string, maxBytes int64) ([]Hook, []Skill) {
	hooks := map[string]*Hook{}
	skills := map[string]int{}
	for _, p := range paths {
		scanOne(p, maxBytes, hooks, skills)
	}
	var hs []Hook
	for _, h := range hooks {
		hs = append(hs, *h)
	}
	sort.Slice(hs, func(i, j int) bool {
		if hs[i].TotalMS != hs[j].TotalMS {
			return hs[i].TotalMS > hs[j].TotalMS
		}
		return hs[i].Name < hs[j].Name
	})
	var ss []Skill
	for n, u := range skills {
		ss = append(ss, Skill{Name: n, Uses: u})
	}
	sort.Slice(ss, func(i, j int) bool {
		if ss[i].Uses != ss[j].Uses {
			return ss[i].Uses > ss[j].Uses
		}
		return ss[i].Name < ss[j].Name
	})
	return hs, ss
}

type rec struct {
	Attachment *struct {
		Type       string `json:"type"`
		HookEvent  string `json:"hookEvent"`
		Command    string `json:"command"`
		DurationMS int64  `json:"durationMs"`
		ExitCode   any    `json:"exitCode"`
		TimedOut   bool   `json:"timedOut"`
	} `json:"attachment"`
	Message *struct {
		Content json.RawMessage `json:"content"`
	} `json:"message"`
}

func scanOne(path string, maxBytes int64, hooks map[string]*Hook, skills map[string]int) {
	f, err := os.Open(path)
	if err != nil {
		return
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return
	}
	start := fi.Size() - maxBytes
	if start < 0 {
		start = 0
	}
	if _, err := f.Seek(start, io.SeekStart); err != nil {
		return
	}
	br := bufio.NewReaderSize(f, 64<<10)
	if start > 0 {
		_, _ = br.ReadString('\n') // drop the partial first line
	}
	for {
		line, err := br.ReadBytes('\n')
		if len(line) > 0 && len(line) <= maxLine {
			handle(line, hooks, skills)
		}
		if err != nil {
			return
		}
	}
}

func handle(line []byte, hooks map[string]*Hook, skills map[string]int) {
	isHook := strings.Contains(string(line[:min(len(line), 400)]), `"attachment"`) || strings.Contains(string(line), `"hook_`)
	isSkill := strings.Contains(string(line), `"name":"Skill"`)
	if !isHook && !isSkill {
		return
	}
	var r rec
	if json.Unmarshal(line, &r) != nil {
		return
	}
	if a := r.Attachment; a != nil && strings.HasPrefix(a.Type, "hook_") && a.Command != "" {
		name := hookName(a.Command)
		h := hooks[name]
		if h == nil {
			h = &Hook{Name: name, Event: a.HookEvent}
			hooks[name] = h
		}
		h.Runs++
		h.TotalMS += a.DurationMS
		if a.DurationMS > h.MaxMS {
			h.MaxMS = a.DurationMS
		}
		if code := fmt.Sprint(a.ExitCode); a.ExitCode != nil && code != "0" {
			h.Failed++
		}
		if a.TimedOut {
			h.Timeouts++
		}
	}
	if r.Message != nil && isSkill {
		var blocks []struct {
			Name  string `json:"name"`
			Input struct {
				Skill string `json:"skill"`
			} `json:"input"`
		}
		if json.Unmarshal(r.Message.Content, &blocks) == nil {
			for _, b := range blocks {
				if b.Name == "Skill" && b.Input.Skill != "" {
					skills[b.Input.Skill]++
				}
			}
		}
	}
}

// Flag marks hooks that are slow per run or fail often.
func Flag(hs []Hook) {
	for i := range hs {
		h := &hs[i]
		switch {
		case h.Runs > 0 && h.TotalMS/int64(h.Runs) >= 2000:
			h.Flag = fmt.Sprintf("slow: %.1f s per run", float64(h.TotalMS)/float64(h.Runs)/1000)
		case h.Failed*3 >= h.Runs && h.Failed >= 2:
			h.Flag = fmt.Sprintf("fails %d of %d runs", h.Failed, h.Runs)
		}
	}
}

type mcpDef struct {
	Type    string   `json:"type"`
	Command string   `json:"command"`
	Args    []string `json:"args"`
	URL     string   `json:"url"`
}

func readJSON(p string, v any) bool {
	b, err := os.ReadFile(p)
	return err == nil && json.Unmarshal(b, v) == nil
}

// MCPServers lists the MCP servers configured in ~/.claude.json (user and per project), in each config
// dir's settings and in installed plugins, with the memory their processes use right now.
func MCPServers(home string, configDirs []string, procRoot string) []MCP {
	type found struct {
		name, source string
		def          mcpDef
	}
	var all []found
	type top struct {
		Servers  map[string]mcpDef `json:"mcpServers"`
		Projects map[string]struct {
			Servers map[string]mcpDef `json:"mcpServers"`
		} `json:"projects"`
	}
	readTop := func(path, scope string) {
		var tp top
		if !readJSON(path, &tp) {
			return
		}
		for n, d := range tp.Servers {
			all = append(all, found{n, scope, d})
		}
		for p, pr := range tp.Projects {
			for n, d := range pr.Servers {
				all = append(all, found{n, "project " + p, d})
			}
		}
	}
	readTop(filepath.Join(home, ".claude.json"), "user")
	for _, cd := range configDirs {
		if filepath.Clean(cd) != filepath.Join(home, ".claude") {
			readTop(filepath.Join(cd, ".claude.json"), "user ("+filepath.Base(cd)+")")
		}
	}
	seenPlug := map[string]bool{}
	for _, cd := range configDirs {
		var ip struct {
			Plugins map[string][]struct {
				InstallPath string `json:"installPath"`
			} `json:"plugins"`
		}
		if !readJSON(filepath.Join(cd, "plugins", "installed_plugins.json"), &ip) {
			continue
		}
		for id, vs := range ip.Plugins {
			for _, v := range vs {
				if seenPlug[v.InstallPath] {
					continue
				}
				seenPlug[v.InstallPath] = true
				var pm struct {
					Servers map[string]mcpDef `json:"mcpServers"`
				}
				if readJSON(filepath.Join(v.InstallPath, ".mcp.json"), &pm) {
					for n, d := range pm.Servers {
						all = append(all, found{n, "plugin " + strings.SplitN(id, "@", 2)[0], d})
					}
				}
			}
		}
	}
	procs := readProcs(procRoot)
	sort.SliceStable(all, func(i, j int) bool { return all[i].name < all[j].name })
	var out []MCP
	dup := map[string]bool{}
	claimed := map[int]bool{} // a process is counted for one server only
	for _, f := range all {
		key := f.name + "\x00" + f.def.Command + "\x00" + strings.Join(f.def.Args, "\x00") + "\x00" + f.def.URL
		if dup[key] {
			continue // the same server configured at several scopes
		}
		dup[key] = true
		m := MCP{Name: f.name, Source: f.source, Kind: f.def.Type}
		if m.Kind == "" {
			m.Kind = "stdio"
			if f.def.URL != "" {
				m.Kind = "http"
			}
		}
		if m.Kind == "stdio" {
			m.Running, m.RSSMB = match(procs, claimed, f.def)
		}
		out = append(out, m)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].RSSMB != out[j].RSSMB {
			return out[i].RSSMB > out[j].RSSMB
		}
		return out[i].Name < out[j].Name
	})
	return out
}

type proc struct {
	argv  []string
	rssKB int
}

func readProcs(root string) []proc {
	ents, _ := os.ReadDir(root)
	var out []proc
	for _, e := range ents {
		if _, err := strconv.Atoi(e.Name()); err != nil {
			continue
		}
		b, err := os.ReadFile(filepath.Join(root, e.Name(), "cmdline"))
		if err != nil || len(b) == 0 {
			continue
		}
		p := proc{argv: strings.Split(strings.TrimRight(string(b), "\x00"), "\x00")}
		if st, err := os.ReadFile(filepath.Join(root, e.Name(), "status")); err == nil {
			for _, l := range strings.Split(string(st), "\n") {
				if v, ok := strings.CutPrefix(l, "VmRSS:"); ok {
					p.rssKB, _ = strconv.Atoi(strings.Fields(v)[0])
				}
			}
		}
		out = append(out, p)
	}
	return out
}

// launchers start another program, so the command name says nothing about the process that results.
var launchers = map[string]bool{"npx": true, "uvx": true, "bunx": true, "pnpm": true, "yarn": true, "node": true, "bun": true, "deno": true,
	"python": true, "python3": true, "uv": true, "sh": true, "bash": true, "env": true}

// match finds a server's processes from their argument lists. Every non-flag argument of the definition must
// appear in the process (exactly when short, as part of a longer token otherwise), and unless the command is
// a launcher the process must run the same program. Each process is claimed once, so memory is never
// counted for two servers.
func match(procs []proc, claimed map[int]bool, d mcpDef) (bool, int) {
	var want []string
	for _, a := range d.Args {
		if a != "" && !strings.HasPrefix(a, "-") {
			want = append(want, strings.SplitN(a, "@", 2)[0]) // chrome-devtools-mcp@latest -> chrome-devtools-mcp
		}
	}
	cmd := filepath.Base(d.Command)
	if len(want) == 0 && d.Command == "" {
		return false, 0
	}
	var kb int
	run := false
	for i, p := range procs {
		if claimed[i] || len(p.argv) == 0 {
			continue
		}
		if !launchers[cmd] && filepath.Base(p.argv[0]) != cmd {
			continue
		}
		ok := true
		for _, w := range want {
			found := false
			for _, tok := range p.argv[1:] {
				if tok == w || (len(w) > 4 && strings.Contains(tok, w)) {
					found = true
					break
				}
			}
			if !found {
				ok = false
				break
			}
		}
		if ok && (len(want) > 0 || !launchers[cmd]) {
			claimed[i] = true
			run = true
			kb += p.rssKB
		}
	}
	return run, kb / 1024
}
