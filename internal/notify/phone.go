package notify

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"strings"
	"sync"
	"time"
)

// PhoneConfig is the saved choice for pinging a phone through KDE Connect. It is read on every notification, so changing it
// (`xerm phone on|off|device`) takes effect without restarting the daemon.
type PhoneConfig struct {
	Enabled bool   `json:"enabled"`
	Device  string `json:"device"` // KDE Connect device id (kdeconnect-cli --list-available --id-only)
}

// LoadPhone reads the config; a missing or unreadable file means off.
func LoadPhone(path string) PhoneConfig {
	var c PhoneConfig
	if b, err := os.ReadFile(path); err == nil {
		json.Unmarshal(b, &c)
	}
	return c
}

// SavePhone writes the config (private to the user).
func SavePhone(path string, c PhoneConfig) error {
	b, _ := json.Marshal(c)
	return os.WriteFile(path, b, 0o600)
}

// Phone pings the phone with the same title and body as the desktop notification. It never blocks the daemon, gives up after
// 6 seconds, and sends at most one ping per agent per minute so a flapping agent cannot flood the phone.
type Phone struct {
	ConfigPath string
	Run        func(ctx context.Context, name string, args ...string) error // swapped in tests
	Gap        time.Duration

	mu   sync.Mutex
	last map[string]time.Time
	now  func() time.Time
}

// Send implements Notifier.
func (p *Phone) Send(title, body, key string) {
	c := LoadPhone(p.ConfigPath)
	if !c.Enabled || c.Device == "" {
		return
	}
	p.mu.Lock()
	if p.last == nil {
		p.last = map[string]time.Time{}
	}
	now := time.Now
	if p.now != nil {
		now = p.now
	}
	gap := p.Gap
	if gap == 0 {
		gap = time.Minute
	}
	if t, ok := p.last[key]; ok && now().Sub(t) < gap {
		p.mu.Unlock()
		return
	}
	p.last[key] = now()
	p.mu.Unlock()
	msg := strings.Join(strings.Fields(title+": "+body), " ")
	if r := []rune(msg); len(r) > 160 {
		msg = string(r[:160]) + "…"
	}
	run := p.Run
	if run == nil {
		run = func(ctx context.Context, name string, args ...string) error {
			return exec.CommandContext(ctx, name, args...).Run()
		}
	}
	go func() {
		ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
		defer cancel()
		run(ctx, "kdeconnect-cli", "-d", c.Device, "--ping-msg", msg)
	}()
}

// Multi sends one notification to several notifiers.
type Multi []Notifier

// Send implements Notifier.
func (m Multi) Send(title, body, key string) {
	for _, n := range m {
		n.Send(title, body, key)
	}
}
