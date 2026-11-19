package daemon

import (
	"os"
	"runtime/debug"
	"sort"
	"sync"
	"time"

	"xerm/internal/toolbox"
)

type toolboxState struct {
	mu       sync.Mutex
	building bool
	at       time.Time
	cached   map[string]any
}

const (
	toolboxTTL      = 60 * time.Second
	toolboxSessions = 8       // newest sessions scanned for hook and skill use
	toolboxTail     = 3 << 20 // bytes read from the end of each transcript
)

// toolboxOp serves the cached toolbox report and refreshes it in the background, so a click never waits
// and the daemon never scans transcripts on its request path.
func (d *Daemon) toolboxOp() (any, error) {
	ts := &d.tbox
	ts.mu.Lock()
	defer ts.mu.Unlock()
	stale := ts.cached == nil || time.Since(ts.at) > toolboxTTL
	if stale && !ts.building {
		ts.building = true
		go d.buildToolbox()
	}
	out := map[string]any{"building": ts.building}
	for k, v := range ts.cached {
		out[k] = v
	}
	return out, nil
}

func (d *Daemon) buildToolbox() {
	defer debug.FreeOSMemory() // hand the scan buffers back right away
	defer func() {             // a background goroutine is outside the request recover: never let it kill the daemon
		if recover() != nil {
			d.tbox.mu.Lock()
			d.tbox.building, d.tbox.at = false, time.Now()
			d.tbox.mu.Unlock()
		}
	}()
	home, _ := os.UserHomeDir()
	dirs := []string{home + "/.claude"}
	if d.Accounts != nil {
		dirs = dirs[:0]
		for _, a := range d.Accounts.List() {
			dirs = append(dirs, a.Dir)
		}
	}
	views := d.views()
	sort.Slice(views, func(i, j int) bool { return views[i].LastTS > views[j].LastTS })
	var paths []string
	for _, v := range views {
		if len(paths) >= toolboxSessions {
			break
		}
		if p, _, ok := d.Store.TranscriptPath(v.SID); ok {
			paths = append(paths, p)
		}
	}
	hooks, recent := toolbox.ScanTranscripts(paths, toolboxTail)
	used := toolbox.CombineUsage(toolbox.SkillUsage(home, dirs), recent)
	toolbox.Flag(hooks)
	// everything configured shows up, with its cost when it has run recently
	seen := map[string]int{}
	for i, h := range hooks {
		seen[h.Event+"/"+h.Name] = i
		seen["*/"+h.Name] = i
	}
	for _, c := range toolbox.ConfiguredHooks(home, dirs) {
		if i, ok := seen[c.Event+"/"+c.Name]; ok {
			hooks[i].Source = c.Source
		} else if i, ok := seen["*/"+c.Name]; ok {
			hooks[i].Source = c.Source
		} else {
			hooks = append(hooks, c)
		}
	}
	plugins, installed := toolbox.Installed(home, dirs)
	skills := toolbox.MergeSkills(installed, used)
	total, unused := len(skills), 0
	for _, s := range skills {
		if s.Uses == 0 {
			unused++
		}
	}
	if len(skills) > 150 {
		skills = skills[:150]
	}
	if len(hooks) > 80 {
		hooks = hooks[:80]
	}
	res := map[string]any{"hooks": nonNil(hooks), "skills": nonNil(skills), "plugins": nonNil(plugins), "mcp": nonNil(toolbox.MCPServers(home, dirs, "/proc")),
		"skills_total": total, "skills_unused": unused, "sessions_scanned": len(paths)}
	d.tbox.mu.Lock()
	d.tbox.cached, d.tbox.at, d.tbox.building = res, time.Now(), false
	d.tbox.mu.Unlock()
}

func nonNil[T any](s []T) []T {
	if s == nil {
		return []T{}
	}
	return s
}
