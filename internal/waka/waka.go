// Package waka is the opt-in WakaTime link: pull weekly summaries for display and (off by default)
// push heartbeats for agent time wakatime-cli cannot see. The API key never appears in errors or logs.
package waka

import (
	"bufio"
	"bytes"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

// DefaultBase is the WakaTime API root.
const DefaultBase = "https://wakatime.com/api/v1"

// ReadKey reads api_key from a ~/.wakatime.cfg style file.
func ReadKey(path string) (string, bool) {
	f, err := os.Open(path)
	if err != nil {
		return "", false
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		k, v, ok := strings.Cut(sc.Text(), "=")
		if ok && strings.TrimSpace(k) == "api_key" && strings.TrimSpace(v) != "" {
			return strings.TrimSpace(v), true
		}
	}
	return "", false
}

// Client talks to WakaTime.
type Client struct {
	Base  string
	Key   string // plugin API key: summaries and heartbeats
	Token string // OAuth access token: private leaderboards (WakaTime refuses API keys there)
	Now   func() time.Time
	Log   io.Writer // optional diagnostics; never receives the key
	HTTP  *http.Client

	mu       sync.Mutex
	cached   []Day
	at       time.Time
	sent     map[string]int64 // minute key -> unix time sent (pruned hourly)
	failedAt time.Time
}

// Day is one day of WakaTime totals.
type Day struct {
	Date     string
	Seconds  int
	Projects map[string]int
}

func (c *Client) redact(s string) string {
	pairs := []string{}
	for _, secret := range []string{c.Key, c.Token} {
		if secret != "" {
			pairs = append(pairs, secret, "***", base64.StdEncoding.EncodeToString([]byte(secret)), "***")
		}
	}
	if len(pairs) == 0 {
		return s
	}
	return strings.NewReplacer(pairs...).Replace(s)
}

func (c *Client) logf(format string, a ...any) {
	if c.Log != nil {
		fmt.Fprintln(c.Log, c.redact(fmt.Sprintf(format, a...)))
	}
}

func (c *Client) do(method, path string, body []byte) ([]byte, error) {
	return c.req(method, path, body, false)
}

func (c *Client) req(method, path string, body []byte, bearer bool) ([]byte, error) {
	base := c.Base
	if base == "" {
		base = DefaultBase
	}
	req, err := http.NewRequest(method, base+path, bytes.NewReader(body))
	if err != nil {
		return nil, errors.New(c.redact(err.Error()))
	}
	if bearer {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	} else {
		req.Header.Set("Authorization", "Basic "+base64.StdEncoding.EncodeToString([]byte(c.Key)))
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	hc := c.HTTP
	if hc == nil {
		hc = &http.Client{Timeout: 10 * time.Second}
	}
	res, err := hc.Do(req)
	if err != nil {
		c.logf("wakatime request failed: %v", err)
		return nil, errors.New("wakatime unreachable")
	}
	defer res.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(res.Body, 4<<20))
	if res.StatusCode >= 300 {
		c.logf("wakatime %s %s: HTTP %d", method, path, res.StatusCode)
		var e struct {
			Error string `json:"error"`
		}
		msg := ""
		if json.Unmarshal(b, &e) == nil && e.Error != "" {
			msg = ": " + c.redact(e.Error)
			if len(msg) > 200 {
				msg = msg[:200]
			}
		}
		return nil, fmt.Errorf("wakatime returned HTTP %d%s", res.StatusCode, msg)
	}
	return b, nil
}

// Summaries returns the last n days of totals, cached for 15 minutes.
func (c *Client) Summaries(n int) ([]Day, error) {
	c.mu.Lock()
	if c.cached != nil && c.Now().Sub(c.at) < 15*time.Minute {
		defer c.mu.Unlock()
		return c.cached, nil
	}
	if c.failedAt != (time.Time{}) && c.Now().Sub(c.failedAt) < time.Minute {
		defer c.mu.Unlock()
		return nil, errors.New("wakatime unavailable (retrying soon)")
	}
	c.mu.Unlock() // never hold the lock across the network call
	end := c.Now()
	start := end.AddDate(0, 0, -(n - 1))
	b, err := c.do("GET", fmt.Sprintf("/users/current/summaries?start=%s&end=%s", start.Format("2006-01-02"), end.Format("2006-01-02")), nil)
	if err != nil {
		c.mu.Lock()
		c.failedAt = c.Now()
		c.mu.Unlock()
		return nil, err
	}
	var raw struct {
		Data []struct {
			Range struct {
				Date string `json:"date"`
			} `json:"range"`
			Total struct {
				Seconds float64 `json:"total_seconds"`
			} `json:"grand_total"`
			Projects []struct {
				Name    string  `json:"name"`
				Seconds float64 `json:"total_seconds"`
			} `json:"projects"`
		} `json:"data"`
	}
	if json.Unmarshal(b, &raw) != nil {
		return nil, errors.New("unexpected wakatime response")
	}
	out := []Day{}
	for _, d := range raw.Data {
		day := Day{Date: d.Range.Date, Seconds: int(d.Total.Seconds), Projects: map[string]int{}}
		for _, p := range d.Projects {
			day.Projects[p.Name] = int(p.Seconds)
		}
		out = append(out, day)
	}
	c.mu.Lock()
	c.cached, c.at, c.failedAt = out, c.Now(), time.Time{}
	c.mu.Unlock()
	return out, nil
}

// Beat is one moment of agent work to report.
type Beat struct {
	Project string // directory; only its base name is sent
	Agent   string
	At      time.Time
}

// Push sends heartbeats for non-Claude agents (wakatime-cli already reads Claude transcripts), at most
// one per project per minute, and returns how many were sent. It does nothing unless enabled.
func (c *Client) Push(enabled bool, beats []Beat) (int, error) {
	if !enabled {
		return 0, nil
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.sent == nil {
		c.sent = map[string]int64{}
	}
	for k, at := range c.sent {
		if c.Now().Unix()-at > 3600 {
			delete(c.sent, k)
		}
	}
	var hb []map[string]any
	var keys []string
	for _, b := range beats {
		if b.Agent == "claude" || b.Project == "" {
			continue
		}
		name := filepath.Base(strings.TrimRight(b.Project, "/"))
		k := fmt.Sprintf("%s@%d", name, b.At.Unix()/60)
		if _, dup := c.sent[k]; dup {
			continue
		}
		c.sent[k] = c.Now().Unix()
		keys = append(keys, k)
		hb = append(hb, map[string]any{"entity": name, "type": "app", "category": "ai coding", "project": name,
			"time": float64(b.At.Unix()), "is_write": false})
	}
	if len(hb) == 0 {
		return 0, nil
	}
	body, _ := json.Marshal(hb)
	if _, err := c.do("POST", "/users/current/heartbeats.bulk", body); err != nil {
		for _, k := range keys {
			delete(c.sent, k) // retry next time
		}
		return 0, err
	}
	return len(hb), nil
}
