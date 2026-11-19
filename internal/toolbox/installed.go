package toolbox

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// Plugin is a Claude Code plugin installed in one account, with what it brings.
type Plugin struct {
	Name     string `json:"name"`
	Market   string `json:"market"`
	Account  string `json:"account"`
	Enabled  bool   `json:"enabled"`
	Skills   int    `json:"skills"`
	Agents   int    `json:"agents"`
	Commands int    `json:"commands"`
	Hooks    bool   `json:"hooks"`
	MCP      bool   `json:"mcp"`
}

// AccountLabel names a config folder for display: "default" for ~/.claude, else the folder name.
func AccountLabel(home, dir string) string {
	if filepath.Clean(dir) == filepath.Join(home, ".claude") {
		return "default"
	}
	return strings.TrimPrefix(filepath.Base(dir), ".claude-")
}

func count(dir, pattern string) int {
	m, _ := filepath.Glob(filepath.Join(dir, pattern))
	return len(m)
}

// Installed lists the plugins installed in each config folder (enabled ones first) and every skill they and
// the user's own skills folder provide. Reading only: nothing is changed.
func Installed(home string, configDirs []string) ([]Plugin, []Skill) {
	var plugins []Plugin
	skills := map[string]Skill{}
	for _, cd := range configDirs {
		acct := AccountLabel(home, cd)
		var ip struct {
			Plugins map[string][]struct {
				InstallPath string `json:"installPath"`
			} `json:"plugins"`
		}
		var st struct {
			Enabled map[string]bool `json:"enabledPlugins"`
		}
		readJSON(filepath.Join(cd, "plugins", "installed_plugins.json"), &ip)
		readJSON(filepath.Join(cd, "settings.json"), &st)
		for id, vs := range ip.Plugins {
			if len(vs) == 0 {
				continue
			}
			name, market, _ := strings.Cut(id, "@")
			p := Plugin{Name: name, Market: market, Account: acct, Enabled: st.Enabled[id]}
			dir := vs[0].InstallPath
			p.Skills, p.Agents, p.Commands = count(dir, "skills/*/SKILL.md"), count(dir, "agents/*.md"), count(dir, "commands/*.md")
			_, herr := os.Stat(filepath.Join(dir, "hooks", "hooks.json"))
			_, merr := os.Stat(filepath.Join(dir, ".mcp.json"))
			p.Hooks, p.MCP = herr == nil, merr == nil
			plugins = append(plugins, p)
			if p.Enabled {
				m, _ := filepath.Glob(filepath.Join(dir, "skills", "*", "SKILL.md"))
				for _, f := range m {
					n := name + ":" + filepath.Base(filepath.Dir(f))
					skills[n] = Skill{Name: n, Installed: true, Source: "plugin " + name}
				}
			}
		}
		m, _ := filepath.Glob(filepath.Join(cd, "skills", "*", "SKILL.md"))
		for _, f := range m {
			n := filepath.Base(filepath.Dir(f))
			skills[n] = Skill{Name: n, Installed: true, Source: "your skills (" + acct + ")"}
		}
	}
	sort.Slice(plugins, func(i, j int) bool {
		if plugins[i].Enabled != plugins[j].Enabled {
			return plugins[i].Enabled
		}
		if plugins[i].Account != plugins[j].Account {
			return plugins[i].Account < plugins[j].Account
		}
		return plugins[i].Name < plugins[j].Name
	})
	var out []Skill
	for _, s := range skills {
		out = append(out, s)
	}
	return plugins, out
}

// MergeSkills combines installed skills with use counts: used ones first (most used first), then the
// installed ones nobody has called, by name.
func MergeSkills(installed, used []Skill) []Skill {
	by := map[string]Skill{}
	for _, s := range installed {
		by[s.Name] = s
	}
	for _, u := range used {
		s := by[u.Name]
		if s.Name == "" {
			s = Skill{Name: u.Name, Source: "no longer installed"}
		}
		s.Uses, s.LastUsed = u.Uses, u.LastUsed
		by[u.Name] = s
	}
	out := make([]Skill, 0, len(by))
	for _, s := range by {
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Uses != out[j].Uses {
			return out[i].Uses > out[j].Uses
		}
		return out[i].Name < out[j].Name
	})
	return out
}

type hookSpec struct {
	Hooks []struct {
		Command string `json:"command"`
	} `json:"hooks"`
}

// ConfiguredHooks lists the hooks set up in each account's settings and in enabled plugins, by the
// script they run, with the event they fire on. Cost comes from ScanTranscripts; these have no runs yet.
func ConfiguredHooks(home string, configDirs []string) []Hook {
	seen := map[string]bool{}
	var out []Hook
	add := func(event string, specs []hookSpec, source string) {
		for _, s := range specs {
			for _, h := range s.Hooks {
				if h.Command == "" {
					continue
				}
				name := hookName(h.Command)
				if seen[event+"/"+name] {
					continue
				}
				seen[event+"/"+name] = true
				out = append(out, Hook{Name: name, Event: event, Source: source})
			}
		}
	}
	for _, cd := range configDirs {
		acct := AccountLabel(home, cd)
		var st struct {
			Hooks   map[string][]hookSpec `json:"hooks"`
			Enabled map[string]bool       `json:"enabledPlugins"`
		}
		readJSON(filepath.Join(cd, "settings.json"), &st)
		for ev, specs := range st.Hooks {
			add(ev, specs, "settings ("+acct+")")
		}
		var ip struct {
			Plugins map[string][]struct {
				InstallPath string `json:"installPath"`
			} `json:"plugins"`
		}
		readJSON(filepath.Join(cd, "plugins", "installed_plugins.json"), &ip)
		for id, vs := range ip.Plugins {
			if !st.Enabled[id] || len(vs) == 0 {
				continue
			}
			var ph struct {
				Hooks map[string][]hookSpec `json:"hooks"`
			}
			if b, err := os.ReadFile(filepath.Join(vs[0].InstallPath, "hooks", "hooks.json")); err == nil && json.Unmarshal(b, &ph) == nil {
				for ev, specs := range ph.Hooks {
					add(ev, specs, "plugin "+strings.SplitN(id, "@", 2)[0])
				}
			}
		}
	}
	return out
}

// SkillUsage reads the lifetime skill use counts Claude Code keeps itself (skillUsage in each account's
// .claude.json), summed over accounts. It is the whole history, unlike the recent-transcript scan, which
// only sees the tail of very large sessions.
func SkillUsage(home string, configDirs []string) []Skill {
	by := map[string]*Skill{}
	files := map[string]bool{}
	for _, cd := range configDirs {
		p := filepath.Join(cd, ".claude.json")
		if filepath.Clean(cd) == filepath.Join(home, ".claude") {
			p = filepath.Join(home, ".claude.json") // the default account keeps it beside the folder
		}
		files[p] = true
	}
	for p := range files {
		var cj struct {
			Usage map[string]struct {
				Count int   `json:"usageCount"`
				Last  int64 `json:"lastUsedAt"`
			} `json:"skillUsage"`
		}
		if !readJSON(p, &cj) {
			continue
		}
		for n, u := range cj.Usage {
			s := by[n]
			if s == nil {
				s = &Skill{Name: n}
				by[n] = s
			}
			s.Uses += u.Count
			if l := u.Last / 1000; l > s.LastUsed {
				s.LastUsed = l
			}
		}
	}
	var out []Skill
	for _, s := range by {
		out = append(out, *s)
	}
	return out
}

// CombineUsage merges two use lists, keeping the larger count and the later last-use time per skill.
func CombineUsage(a, b []Skill) []Skill {
	by := map[string]Skill{}
	for _, list := range [][]Skill{a, b} {
		for _, s := range list {
			c := by[s.Name]
			c.Name = s.Name
			if s.Uses > c.Uses {
				c.Uses = s.Uses
			}
			if s.LastUsed > c.LastUsed {
				c.LastUsed = s.LastUsed
			}
			by[s.Name] = c
		}
	}
	out := make([]Skill, 0, len(by))
	for _, s := range by {
		out = append(out, s)
	}
	return out
}
