// Package vpn gives xerm's browser a location-switching exit that costs nothing: Tor with a chosen exit country, or any
// WireGuard configuration you own (Proton Free, Windscribe Free, your own server, Cloudflare WARP) run in user space
// through wireproxy. Both end up as a local SOCKS5 proxy; the browser sends a profile's traffic through it.
package vpn

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Location is one place traffic can come out of.
type Location struct {
	ID      string `json:"id"`      // tor:us or wg:<file name>
	Kind    string `json:"kind"`    // tor | wg
	Name    string `json:"name"`    // shown to the user
	Country string `json:"country"` // two-letter code when known
}

// Status describes the one connection xerm keeps.
type Status struct {
	State    string `json:"state"` // off | connecting | on | failed
	Location string `json:"location,omitempty"`
	Name     string `json:"name,omitempty"`
	Port     int    `json:"port,omitempty"`
	Since    int64  `json:"since,omitempty"`
	Err      string `json:"err,omitempty"`
	HasTor   bool   `json:"has_tor"`
	HasWG    bool   `json:"has_wireproxy"`
}

// Proc is a running helper program.
type Proc interface {
	Kill() error
	Done() <-chan struct{}
}

// Manager owns the helper processes. Run starts one (exec in production, a fake in tests).
type Manager struct {
	Dir        string // ~/.local/share/xerm/vpn
	TorBin     string
	WireBin    string
	Run        func(name string, args []string, logPath string) (Proc, error)
	Ready      func(port int) bool // true once the local proxy accepts connections
	BootWait   time.Duration
	NordURL    string   // NordVPN API (tests)
	CheckURLs  []string // where ExitInfo asks (tests)
	AutoFind   bool     // look for tor and wireproxy again when missing (set by New)
	mu         sync.Mutex
	st         Status
	proc       Proc
	generation int
}

var torCountries = []Location{
	{"tor:us", "tor", "United States", "us"}, {"tor:gb", "tor", "United Kingdom", "gb"}, {"tor:de", "tor", "Germany", "de"},
	{"tor:fr", "tor", "France", "fr"}, {"tor:nl", "tor", "Netherlands", "nl"}, {"tor:se", "tor", "Sweden", "se"},
	{"tor:ch", "tor", "Switzerland", "ch"}, {"tor:ca", "tor", "Canada", "ca"}, {"tor:jp", "tor", "Japan", "jp"},
	{"tor:sg", "tor", "Singapore", "sg"}, {"tor:au", "tor", "Australia", "au"}, {"tor:br", "tor", "Brazil", "br"},
	{"tor:in", "tor", "India", "in"}, {"tor:za", "tor", "South Africa", "za"}, {"tor:ro", "tor", "Romania", "ro"},
	{"tor:pl", "tor", "Poland", "pl"}, {"tor:fi", "tor", "Finland", "fi"}, {"tor:no", "tor", "Norway", "no"},
	{"tor:it", "tor", "Italy", "it"}, {"tor:es", "tor", "Spain", "es"}, {"tor:ie", "tor", "Ireland", "ie"},
	{"tor:at", "tor", "Austria", "at"}, {"tor:cz", "tor", "Czechia", "cz"}, {"tor:hk", "tor", "Hong Kong", "hk"},
	{"tor:kr", "tor", "South Korea", "kr"}, {"tor:ua", "tor", "Ukraine", "ua"}, {"tor:is", "tor", "Iceland", "is"},
	{"tor:lu", "tor", "Luxembourg", "lu"},
}

const (
	torPort  = 19050
	wgPort   = 19051
	idPatten = `^[A-Za-z0-9._ -]{1,60}$`
)

var idRe = regexp.MustCompile(idPatten)

// New returns a Manager that finds tor and wireproxy on this machine.
func New(dir string) *Manager {
	m := &Manager{Dir: dir, BootWait: 90 * time.Second, AutoFind: true}
	m.findTools()
	m.Run = execRun
	m.Ready = func(port int) bool {
		c, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", port), 400*time.Millisecond)
		if err == nil {
			c.Close()
		}
		return err == nil
	}
	return m
}

// findTools looks for tor and wireproxy. It runs again whenever one is missing, so installing Tor while xerm runs just works.
func (m *Manager) findTools() {
	if !m.AutoFind {
		return
	}
	if !m.AutoFind {
		return
	}
	if m.TorBin == "" {
		m.TorBin = firstExisting(lookPath("tor"), "/usr/bin/tor", "/usr/sbin/tor")
	}
	if m.WireBin == "" {
		home, _ := os.UserHomeDir()
		m.WireBin = firstExisting(filepath.Join(m.Dir, "..", "vendor", "wireproxy"), filepath.Join(home, ".local", "bin", "wireproxy"), lookPath("wireproxy"))
	}
}

func lookPath(name string) string {
	p, _ := exec.LookPath(name)
	return p
}

func firstExisting(paths ...string) string {
	for _, p := range paths {
		if p == "" {
			continue
		}
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			return p
		}
	}
	return ""
}

type execProc struct {
	cmd  *exec.Cmd
	done chan struct{}
}

func (p *execProc) Kill() error {
	if p.cmd.Process == nil {
		return nil
	}
	return p.cmd.Process.Kill()
}
func (p *execProc) Done() <-chan struct{} { return p.done }

func execRun(name string, args []string, logPath string) (Proc, error) {
	cmd := exec.Command(name, args...)
	if logPath != "" {
		if f, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600); err == nil {
			cmd.Stdout, cmd.Stderr = f, f
		}
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGTERM} // never outlives the daemon
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	p := &execProc{cmd: cmd, done: make(chan struct{})}
	go func() { _ = cmd.Wait(); close(p.done) }()
	return p, nil
}

// Locations lists what can be connected to now: Tor countries when tor is installed, and every WireGuard file added.
func (m *Manager) Locations() []Location {
	m.mu.Lock()
	if m.TorBin == "" || m.WireBin == "" {
		m.findTools()
	}
	m.mu.Unlock()
	var out []Location
	if m.TorBin != "" {
		out = append(out, torCountries...)
	}
	files, _ := filepath.Glob(filepath.Join(m.Dir, "wg", "*.conf"))
	sort.Strings(files)
	for _, f := range files {
		name := strings.TrimSuffix(filepath.Base(f), ".conf")
		loc := Location{ID: "wg:" + name, Kind: "wg", Name: name, Country: countryFromName(name)}
		if code, ok := strings.CutPrefix(name, "nord-"); ok && len(code) == 2 {
			loc.Name, loc.Country = "NordVPN "+countryName(code), code
		}
		out = append(out, loc)
	}
	return out
}

var cc = regexp.MustCompile(`(?i)(?:^|[-_ .])([a-z]{2})(?:[-_ .#0-9]|$)`)

func countryFromName(name string) string {
	if m := cc.FindStringSubmatch(name); m != nil {
		return strings.ToLower(m[1])
	}
	return ""
}

// Status returns the current state, with whether the helpers are installed.
func (m *Manager) Status() Status {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.TorBin == "" || m.WireBin == "" {
		m.findTools()
	}
	s := m.st
	if s.State == "" {
		s.State = "off"
	}
	s.HasTor, s.HasWG = m.TorBin != "", m.WireBin != ""
	return s
}

func (m *Manager) set(gen int, f func(s *Status)) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if gen == m.generation {
		f(&m.st)
	}
}

// Add copies a WireGuard configuration into xerm's folder (private to you) after checking it looks like one.
func (m *Manager) Add(path string) (Location, error) {
	if strings.Contains(path, "..") || !strings.HasSuffix(strings.ToLower(path), ".conf") {
		return Location{}, errors.New("choose a WireGuard configuration file (it ends in .conf)")
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return Location{}, err
	}
	if len(b) > 64<<10 {
		return Location{}, errors.New("that file is too big to be a WireGuard configuration")
	}
	text := string(b)
	if !strings.Contains(text, "[Interface]") || !strings.Contains(text, "[Peer]") || !strings.Contains(text, "PrivateKey") {
		return Location{}, errors.New("that is not a WireGuard configuration (it needs [Interface], [Peer] and a PrivateKey)")
	}
	name := strings.TrimSuffix(filepath.Base(path), filepath.Ext(path))
	name = regexp.MustCompile(`[^A-Za-z0-9._ -]`).ReplaceAllString(name, "_")
	if name == "" || !idRe.MatchString(name) {
		return Location{}, errors.New("give the file a simple name such as us-nyc.conf")
	}
	dir := filepath.Join(m.Dir, "wg")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return Location{}, err
	}
	if err := os.WriteFile(filepath.Join(dir, name+".conf"), b, 0o600); err != nil {
		return Location{}, err
	}
	return Location{ID: "wg:" + name, Kind: "wg", Name: name, Country: countryFromName(name)}, nil
}

// Remove deletes a WireGuard configuration.
func (m *Manager) Remove(id string) error {
	name, ok := strings.CutPrefix(id, "wg:")
	if !ok || !idRe.MatchString(name) {
		return errors.New("unknown location")
	}
	return os.Remove(filepath.Join(m.Dir, "wg", name+".conf"))
}

var stripKeys = regexp.MustCompile(`(?i)^\s*(PostUp|PostDown|PreUp|PreDown|Table|SaveConfig|FwMark)\s*=`)

// wireproxyConfig is the WireGuard file plus the local SOCKS5 listener, minus the wg-quick-only lines wireproxy rejects.
func wireproxyConfig(conf string, port int) string {
	var keep []string
	sc := bufio.NewScanner(strings.NewReader(conf))
	for sc.Scan() {
		if !stripKeys.MatchString(sc.Text()) {
			keep = append(keep, sc.Text())
		}
	}
	return strings.Join(keep, "\n") + fmt.Sprintf("\n\n[Socks5]\nBindAddress = 127.0.0.1:%d\n", port)
}

func torrc(dir, cc string, port int) string {
	return fmt.Sprintf("SocksPort 127.0.0.1:%d\nDataDirectory %s\nExitNodes {%s}\nStrictNodes 1\nAvoidDiskWrites 1\nLog notice stdout\n", port, filepath.Join(dir, "tor", "data"), cc)
}

// Connect switches to a location, replacing any connection. It returns at once; Status shows progress.
func (m *Manager) Connect(id string) error {
	loc, ok := m.find(id)
	if !ok {
		return errors.New("unknown location")
	}
	m.Disconnect()
	m.mu.Lock()
	m.generation++
	gen := m.generation
	port := wgPort
	bin := m.WireBin
	if loc.Kind == "tor" {
		port, bin = torPort, m.TorBin
	}
	if bin == "" {
		m.mu.Unlock()
		if loc.Kind == "tor" {
			return errors.New("Tor is not installed: run sudo apt install tor, then sudo systemctl disable --now tor")
		}
		return errors.New("wireproxy is not installed")
	}
	m.st = Status{State: "connecting", Location: loc.ID, Name: loc.Name, Port: port, Since: time.Now().Unix()}
	m.mu.Unlock()
	if err := os.MkdirAll(filepath.Join(m.Dir, "run"), 0o700); err != nil {
		m.set(gen, func(s *Status) { s.State, s.Err = "failed", err.Error() })
		return err
	}
	var args []string
	log := filepath.Join(m.Dir, "run", loc.Kind+".log")
	switch loc.Kind {
	case "tor":
		_ = os.MkdirAll(filepath.Join(m.Dir, "tor", "data"), 0o700)
		rc := filepath.Join(m.Dir, "tor", "torrc")
		if err := os.WriteFile(rc, []byte(torrc(m.Dir, loc.Country, port)), 0o600); err != nil {
			m.set(gen, func(s *Status) { s.State, s.Err = "failed", err.Error() })
			return err
		}
		args = []string{"-f", rc}
	default:
		name := strings.TrimPrefix(loc.ID, "wg:")
		raw, err := os.ReadFile(filepath.Join(m.Dir, "wg", name+".conf"))
		if err != nil {
			m.set(gen, func(s *Status) { s.State, s.Err = "failed", "that configuration is gone" })
			return err
		}
		rc := filepath.Join(m.Dir, "run", "wireproxy.conf")
		if err := os.WriteFile(rc, []byte(wireproxyConfig(string(raw), port)), 0o600); err != nil {
			return err
		}
		args = []string{"-c", rc}
	}
	proc, err := m.Run(bin, args, log)
	if err != nil {
		m.set(gen, func(s *Status) { s.State, s.Err = "failed", err.Error() })
		return err
	}
	m.mu.Lock()
	m.proc = proc
	m.mu.Unlock()
	go m.watch(gen, proc, loc, port, log)
	return nil
}

// watch moves the status to on once the proxy accepts connections (and for Tor once it has built a circuit), or to failed.
func (m *Manager) watch(gen int, proc Proc, loc Location, port int, log string) {
	deadline := time.Now().Add(m.BootWait)
	for time.Now().Before(deadline) {
		select {
		case <-proc.Done():
			m.set(gen, func(s *Status) { s.State, s.Err = "failed", tail(log, "the helper stopped") })
			return
		case <-time.After(300 * time.Millisecond):
		}
		if m.Ready(port) && (loc.Kind != "tor" || bootstrapped(log)) {
			m.set(gen, func(s *Status) { s.State, s.Err = "on", "" })
			select {
			case <-proc.Done():
				m.set(gen, func(s *Status) { s.State, s.Err = "failed", tail(log, "the connection ended") })
			}
			return
		}
	}
	m.set(gen, func(s *Status) {
		s.State, s.Err = "failed", "timed out: "+tail(log, "no answer from the "+loc.Kind+" helper")
	})
}

func bootstrapped(log string) bool {
	b, _ := os.ReadFile(log)
	return strings.Contains(string(b), "Bootstrapped 100%")
}

// tail is the last useful line of a helper's log, with anything key-like removed.
func tail(path, fallback string) string {
	b, err := os.ReadFile(path)
	if err != nil || len(b) == 0 {
		return fallback
	}
	lines := strings.Split(strings.TrimSpace(string(b)), "\n")
	last := lines[len(lines)-1]
	if len(last) > 160 {
		last = last[:160]
	}
	if strings.Contains(strings.ToLower(last), "key") {
		return fallback
	}
	return last
}

func (m *Manager) find(id string) (Location, bool) {
	for _, l := range m.Locations() {
		if l.ID == id {
			return l, true
		}
	}
	return Location{}, false
}

// Disconnect stops the helper. The browser, seeing the state change, stops using the proxy.
func (m *Manager) Disconnect() {
	m.mu.Lock()
	m.generation++
	p := m.proc
	m.proc = nil
	m.st = Status{State: "off"}
	m.mu.Unlock()
	if p != nil {
		_ = p.Kill()
		select {
		case <-p.Done():
		case <-time.After(2 * time.Second):
		}
	}
}

// exitEndpoints are tried in order: public services that tell you where a connection appears to come from. Some refuse Tor exits.
var exitEndpoints = []string{"https://ipwho.is/", "https://ipinfo.io/json", "https://check.torproject.org/api/ip"}

// ExitInfo asks where the connection appears to come from, through the local proxy. It runs only when the user asks (xerm
// makes no network calls by default).
func (m *Manager) ExitInfo(ctx context.Context) (map[string]string, error) {
	st := m.Status()
	if st.State != "on" {
		return nil, errors.New("not connected")
	}
	tr := &http.Transport{DialContext: socksDialer(fmt.Sprintf("127.0.0.1:%d", st.Port))}
	cl := &http.Client{Transport: tr, Timeout: 25 * time.Second}
	var last error
	for _, ep := range m.endpoints() {
		req, _ := http.NewRequestWithContext(ctx, "GET", ep, nil)
		req.Header.Set("Accept", "application/json")
		resp, err := cl.Do(req)
		if err != nil {
			last = err
			continue
		}
		var raw map[string]any
		err = jsonDecode(resp.Body, &raw)
		resp.Body.Close()
		if err != nil || resp.StatusCode != 200 {
			last = errors.New("that service did not answer in a usable way")
			continue
		}
		out := map[string]string{}
		pick := func(dst string, keys ...string) {
			for _, k := range keys {
				if v, ok := raw[k].(string); ok && v != "" {
					out[dst] = v
					return
				}
			}
		}
		pick("ip", "ip", "IP")
		pick("city", "city")
		pick("country", "country_code", "country")
		if conn, ok := raw["connection"].(map[string]any); ok {
			if v, ok := conn["org"].(string); ok {
				out["org"] = v
			}
		}
		pick("org", "org")
		if out["ip"] != "" {
			if v, ok := raw["IsTor"].(bool); ok && v {
				out["tor"] = "yes"
			}
			return out, nil
		}
		last = errors.New("no address in the answer")
	}
	if last == nil {
		last = errors.New("no service answered")
	}
	return nil, last
}

func (m *Manager) endpoints() []string {
	if len(m.CheckURLs) > 0 {
		return m.CheckURLs
	}
	return exitEndpoints
}
