// Package usage tracks Claude Code session-limit usage (5-hour and 7-day windows) from the live data
// that the status-line tap writes, computes the burn rate, and raises early warnings.
package usage

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"time"
)

// Live is the latest usage figures reported by one Claude Code session.
type Live struct {
	SessionID      string  `json:"session_id"`
	FiveHourPct    float64 `json:"five_hour_pct"`
	FiveHourResets int64   `json:"five_hour_resets"`
	SevenDayPct    float64 `json:"seven_day_pct"`
	SevenDayResets int64   `json:"seven_day_resets"`
	ContextPct     float64 `json:"context_pct"`
	CostUSD        float64 `json:"cost_usd"`
	UpdatedAt      int64   `json:"updated_at"`
	ConfigDir      string  `json:"config_dir,omitempty"` // CLAUDE_CONFIG_DIR of the session ("" = the default account)
}

// statusLine is the subset of Claude Code's status-line JSON that xerm reads.
type statusLine struct {
	SessionID  string `json:"session_id"`
	RateLimits struct {
		FiveHour struct {
			Used   float64 `json:"used_percentage"`
			Resets int64   `json:"resets_at"`
		} `json:"five_hour"`
		SevenDay struct {
			Used   float64 `json:"used_percentage"`
			Resets int64   `json:"resets_at"`
		} `json:"seven_day"`
	} `json:"rate_limits"`
	ContextWindow struct {
		Used float64 `json:"used_percentage"`
	} `json:"context_window"`
	Cost struct {
		Total float64 `json:"total_cost_usd"`
	} `json:"cost"`
}

// ParseStatusLine extracts a Live from the status-line JSON; ok is false when it has no session id.
func ParseStatusLine(b []byte) (Live, bool) {
	var s statusLine
	if json.Unmarshal(b, &s) != nil || s.SessionID == "" {
		return Live{}, false
	}
	return Live{
		SessionID: s.SessionID, FiveHourPct: s.RateLimits.FiveHour.Used, FiveHourResets: s.RateLimits.FiveHour.Resets,
		SevenDayPct: s.RateLimits.SevenDay.Used, SevenDayResets: s.RateLimits.SevenDay.Resets,
		ContextPct: s.ContextWindow.Used, CostUSD: s.Cost.Total, UpdatedAt: time.Now().Unix(),
	}, true
}

// WriteLive stores l atomically as dir/<session_id>.json.
func WriteLive(dir string, l Live) error {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	b, err := json.Marshal(l)
	if err != nil {
		return err
	}
	final := filepath.Join(dir, filepath.Base(l.SessionID)+".json")
	tmp := final + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, final)
}

// ReadLive returns every valid live file in dir.
func ReadLive(dir string) []Live {
	paths, _ := filepath.Glob(filepath.Join(dir, "*.json"))
	var out []Live
	for _, p := range paths {
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var l Live
		if json.Unmarshal(b, &l) == nil && l.SessionID != "" {
			out = append(out, l)
		}
	}
	return out
}

// Sample is one observation of the 5-hour usage percentage.
type Sample struct {
	T   int64
	Pct float64
}

// BurnRate returns percentage points per hour over the latest non-decreasing run of samples
// (a drop means a new window started). It returns 0 when the rate cannot be known.
func BurnRate(samples []Sample) float64 {
	n := len(samples)
	if n < 2 {
		return 0
	}
	start := n - 1
	for start > 0 && samples[start-1].Pct <= samples[start].Pct {
		start--
	}
	first, last := samples[start], samples[n-1]
	span := float64(last.T - first.T)
	if span < 60 {
		return 0
	}
	return (last.Pct - first.Pct) / (span / 3600)
}

// TimeToLimit is how long until 100% at the given rate; negative means unknown (rate <= 0).
func TimeToLimit(pct, rate float64) time.Duration {
	if rate <= 0 {
		return -1
	}
	if pct >= 100 {
		return 0
	}
	return time.Duration((100 - pct) / rate * float64(time.Hour))
}

// Thresholds control when warnings fire.
type Thresholds struct {
	PrepareAt   float64       // percent: prepare handoffs
	PauseAt     float64       // percent: offer to pause new work
	PauseWithin time.Duration // projected time to the limit: offer to pause new work
}

// DefaultThresholds are 80%, 90% and 30 minutes.
func DefaultThresholds() Thresholds {
	return Thresholds{PrepareAt: 80, PauseAt: 90, PauseWithin: 30 * time.Minute}
}

// Warning is an early warning about the 5-hour window.
type Warning struct {
	Kind    string `json:"kind"` // prepare-handoff | offer-pause
	Message string `json:"message"`
}

// Warnings returns the warnings that apply to l at the given burn rate (percent per hour).
func Warnings(l Live, rate float64, th Thresholds, now time.Time) []Warning {
	var w []Warning
	if l.FiveHourPct >= th.PrepareAt {
		w = append(w, Warning{"prepare-handoff", fmt.Sprintf("%.0f%% of the 5-hour window is used", l.FiveHourPct)})
	}
	ttl := TimeToLimit(l.FiveHourPct, rate)
	soon := l.FiveHourPct >= th.PrepareAt && ttl >= 0 && ttl < th.PauseWithin
	if l.FiveHourPct >= th.PauseAt || soon {
		msg := fmt.Sprintf("%.0f%% used", l.FiveHourPct)
		if ttl >= 0 {
			msg += fmt.Sprintf(", limit in about %d min at this pace", int(ttl.Minutes()))
		}
		w = append(w, Warning{"offer-pause", msg})
	}
	return w
}

// Summary is what clients show: the account-wide limits, the pace and the warnings.
type Summary struct {
	Known            bool      `json:"known"`
	FiveHourPct      float64   `json:"five_hour_pct"`
	SevenDayPct      float64   `json:"seven_day_pct"`
	FiveHourResetsAt int64     `json:"five_hour_resets_at"` // epoch seconds, 0 if unknown
	FiveHourResetsIn int64     `json:"five_hour_resets_in"` // seconds, 0 if unknown
	SevenDayResetsIn int64     `json:"seven_day_resets_in"`
	RatePerHour      float64   `json:"rate_per_hour"`
	ETASeconds       int64     `json:"eta_seconds"` // projected seconds to the 5-hour limit, -1 unknown
	Warnings         []Warning `json:"warnings"`
	Account          string    `json:"account,omitempty"` // which Claude account these numbers belong to
}

// Summarize builds a Summary from the newest live file (limits are account-wide) and recent samples.
func Summarize(lives []Live, samples []Sample, th Thresholds, now time.Time) Summary {
	if len(lives) == 0 {
		return Summary{ETASeconds: -1}
	}
	newest := lives[0]
	for _, l := range lives[1:] {
		if l.UpdatedAt > newest.UpdatedAt {
			newest = l
		}
	}
	if newest.FiveHourResets > 0 && now.Unix() > newest.FiveHourResets {
		newest.FiveHourPct = 0 // that window has ended; the file is stale
	}
	if newest.SevenDayResets > 0 && now.Unix() > newest.SevenDayResets {
		newest.SevenDayPct = 0
	}
	rate := BurnRate(samples)
	s := Summary{Known: true, FiveHourPct: newest.FiveHourPct, SevenDayPct: newest.SevenDayPct, RatePerHour: rate, ETASeconds: -1,
		Warnings: Warnings(newest, rate, th, now)}
	if d := TimeToLimit(newest.FiveHourPct, rate); d >= 0 {
		s.ETASeconds = int64(d.Seconds())
	}
	s.FiveHourResetsAt = newest.FiveHourResets
	if r := newest.FiveHourResets - now.Unix(); r > 0 {
		s.FiveHourResetsIn = r
	}
	if r := newest.SevenDayResets - now.Unix(); r > 0 {
		s.SevenDayResetsIn = r
	}
	return s
}
