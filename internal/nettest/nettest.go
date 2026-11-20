// Package nettest measures the internet speed on demand: latency, download and upload. It only runs when asked
// (xerm makes no network calls by default) and talks to one public speed-test endpoint.
package nettest

import (
	"context"
	"errors"
	"io"
	"net/http"
	"sort"
	"sync"
	"time"
)

// Result is the state of a test: phase is idle, ping, download, upload or done.
type Result struct {
	Phase    string  `json:"phase"`
	PingMS   float64 `json:"ping_ms"`
	JitterMS float64 `json:"jitter_ms"`
	DownMbps float64 `json:"down_mbps"`
	UpMbps   float64 `json:"up_mbps"`
	At       int64   `json:"at"`
	Err      string  `json:"err,omitempty"`
}

// Tester runs one test at a time against Base (default Cloudflare's speed endpoint).
type Tester struct {
	Base     string
	Client   *http.Client
	DownTime time.Duration // how long to download for
	UpTime   time.Duration
	mu       sync.Mutex
	res      Result
	running  bool
}

func (t *Tester) base() string {
	if t.Base != "" {
		return t.Base
	}
	return "https://speed.cloudflare.com"
}

func (t *Tester) client() *http.Client {
	if t.Client != nil {
		return t.Client
	}
	return &http.Client{Timeout: 40 * time.Second}
}

// Status returns the current or last result.
func (t *Tester) Status() Result {
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.res.Phase == "" {
		return Result{Phase: "idle"}
	}
	return t.res
}

func (t *Tester) set(f func(r *Result)) {
	t.mu.Lock()
	f(&t.res)
	t.mu.Unlock()
}

// Start begins a test in the background; it returns false when one is already running.
func (t *Tester) Start(ctx context.Context) bool {
	t.mu.Lock()
	if t.running {
		t.mu.Unlock()
		return false
	}
	t.running, t.res = true, Result{Phase: "ping"}
	t.mu.Unlock()
	go func() {
		err := t.run(ctx)
		t.mu.Lock()
		t.running = false
		t.res.At = time.Now().Unix()
		if err != nil {
			t.res.Err, t.res.Phase = err.Error(), "done"
		} else {
			t.res.Phase = "done"
		}
		t.mu.Unlock()
	}()
	return true
}

func (t *Tester) run(ctx context.Context) error {
	pings, err := t.ping(ctx, 6)
	if err != nil {
		return errors.New("no internet connection to the speed test server")
	}
	sort.Float64s(pings)
	t.set(func(r *Result) {
		r.PingMS, r.JitterMS, r.Phase = pings[0], pings[len(pings)-1]-pings[0], "download"
	})
	down, err := t.download(ctx)
	if err != nil {
		return err
	}
	t.set(func(r *Result) { r.DownMbps, r.Phase = down, "upload" })
	up, err := t.upload(ctx)
	if err != nil {
		return err
	}
	t.set(func(r *Result) { r.UpMbps = up })
	return nil
}

func (t *Tester) ping(ctx context.Context, n int) ([]float64, error) {
	var out []float64
	for i := 0; i < n; i++ {
		req, _ := http.NewRequestWithContext(ctx, "GET", t.base()+"/__down?bytes=0", nil)
		start := time.Now()
		resp, err := t.client().Do(req)
		if err != nil {
			if len(out) > 0 {
				break
			}
			return nil, err
		}
		_, _ = io.Copy(io.Discard, resp.Body)
		resp.Body.Close()
		out = append(out, float64(time.Since(start).Microseconds())/1000)
	}
	return out, nil
}

// download reads a large response for DownTime and reports megabits per second.
func (t *Tester) download(ctx context.Context) (float64, error) {
	d := t.DownTime
	if d == 0 {
		d = 6 * time.Second
	}
	ctx, cancel := context.WithTimeout(ctx, d+5*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "GET", t.base()+"/__down?bytes=200000000", nil)
	start := time.Now()
	resp, err := t.client().Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	var got int64
	buf := make([]byte, 64<<10)
	for time.Since(start) < d {
		n, err := resp.Body.Read(buf)
		got += int64(n)
		if err != nil {
			break
		}
	}
	secs := time.Since(start).Seconds()
	if got == 0 || secs <= 0 {
		return 0, errors.New("the speed test server sent nothing")
	}
	return float64(got) * 8 / secs / 1e6, nil
}

// slowReader produces zero bytes until its deadline, counting what the server took.
type zeros struct {
	until time.Time
	sent  int64
}

func (z *zeros) Read(p []byte) (int, error) {
	if time.Now().After(z.until) {
		return 0, io.EOF
	}
	z.sent += int64(len(p))
	return len(p), nil
}

// upload streams zeros for UpTime and reports megabits per second.
func (t *Tester) upload(ctx context.Context) (float64, error) {
	d := t.UpTime
	if d == 0 {
		d = 5 * time.Second
	}
	ctx, cancel := context.WithTimeout(ctx, d+8*time.Second)
	defer cancel()
	z := &zeros{until: time.Now().Add(d)}
	req, _ := http.NewRequestWithContext(ctx, "POST", t.base()+"/__up", io.LimitReader(z, 500<<20))
	req.Header.Set("Content-Type", "application/octet-stream")
	start := time.Now()
	resp, err := t.client().Do(req)
	if err != nil {
		return 0, err
	}
	_, _ = io.Copy(io.Discard, resp.Body)
	resp.Body.Close()
	secs := time.Since(start).Seconds()
	if z.sent == 0 || secs <= 0 {
		return 0, errors.New("the upload did not start")
	}
	return float64(z.sent) * 8 / secs / 1e6, nil
}
