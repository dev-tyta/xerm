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
}

// Skill is a skill and how often agents invoked it.
type Skill struct {
	Name string `json:"name"`
	Uses int    `json:"uses"`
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
		return m[len(m)-1]
	}
	cmd = strings.Join(strings.Fields(cmd), " ")
	if len(cmd) > 60 {
		cmd = cmd[:60] + "…"
	}
	return cmd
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
		ss = append(ss, Skill{n, u})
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
	var top struct {
		Servers  map[string]mcpDef `json:"mcpServers"`
		Projects map[string]struct {
			Servers map[string]mcpDef `json:"mcpServers"`
		} `json:"projects"`
	}
	if readJSON(filepath.Join(home, ".claude.json"), &top) {
		for n, d := range top.Servers {
			all = append(all, found{n, "user", d})
		}
		for p, pr := range top.Projects {
			for n, d := range pr.Servers {
				all = append(all, found{n, "project " + p, d})
			}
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
	var out []MCP
	for _, f := range all {
		m := MCP{Name: f.name, Source: f.source, Kind: f.def.Type}
		if m.Kind == "" {
			m.Kind = "stdio"
			if f.def.URL != "" {
				m.Kind = "http"
			}
		}
		if m.Kind == "stdio" {
			m.Running, m.RSSMB = match(procs, f.def)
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
	cmdline string
	rssKB   int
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
		p := proc{cmdline: strings.ReplaceAll(strings.TrimRight(string(b), "\x00"), "\x00", " ")}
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

// match finds the server's processes by its most distinctive token: the last argument that is not a flag,
// or the command itself. shortcut: a name match, so two servers started from the same script count together;
// upgrade to parent-pid tracking if that ever misleads.
func match(procs []proc, d mcpDef) (bool, int) {
	key := d.Command
	for _, a := range d.Args {
		if a != "" && !strings.HasPrefix(a, "-") {
			key = a
		}
	}
	if key == "" {
		return false, 0
	}
	var kb int
	run := false
	for _, p := range procs {
		if strings.Contains(p.cmdline, key) {
			run = true
			kb += p.rssKB
		}
	}
	return run, kb / 1024
}
