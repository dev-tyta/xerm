package notify

import (
	"context"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

type pingRec struct {
	mu   sync.Mutex
	args [][]string
}

func (r *pingRec) run(_ context.Context, name string, args ...string) error {
	r.mu.Lock()
	r.args = append(r.args, append([]string{name}, args...))
	r.mu.Unlock()
	return nil
}

func (r *pingRec) wait(t *testing.T, n int) [][]string {
	t.Helper()
	for i := 0; i < 100; i++ {
		r.mu.Lock()
		got := append([][]string(nil), r.args...)
		r.mu.Unlock()
		if len(got) >= n {
			return got
		}
		time.Sleep(10 * time.Millisecond)
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.args
}

func TestPhoneIsSilentUntilEnabledWithADevice(t *testing.T) {
	path := filepath.Join(t.TempDir(), "phone.json")
	r := &pingRec{}
	p := &Phone{ConfigPath: path, Run: r.run}
	p.Send("a needs you", "x", "k1") // no file: off
	SavePhone(path, PhoneConfig{Enabled: true})
	p.Send("a needs you", "x", "k2") // on but no device
	time.Sleep(50 * time.Millisecond)
	if len(r.wait(t, 0)) != 0 {
		t.Fatalf("pinged while off or without a device: %v", r.args)
	}
	SavePhone(path, PhoneConfig{Enabled: true, Device: "abc123"})
	p.Send("clipxt needs you", "Read   stage_sheet4.png", "k3")
	got := r.wait(t, 1)
	if len(got) != 1 || got[0][1] != "-d" || got[0][2] != "abc123" || got[0][3] != "--ping-msg" || got[0][4] != "clipxt needs you: Read stage_sheet4.png" {
		t.Fatalf("args = %v", got)
	}
}

func TestPhoneSendsOncePerAgentPerGapAndTruncates(t *testing.T) {
	path := filepath.Join(t.TempDir(), "phone.json")
	SavePhone(path, PhoneConfig{Enabled: true, Device: "d"})
	r := &pingRec{}
	clock := time.Unix(1000, 0)
	p := &Phone{ConfigPath: path, Run: r.run, now: func() time.Time { return clock }}
	p.Send("t", "first", "agent1")
	p.Send("t", "again", "agent1") // same agent inside the minute: dropped
	p.Send("t", "other", "agent2")
	if got := r.wait(t, 2); len(got) != 2 {
		t.Fatalf("pings = %v", got)
	}
	clock = clock.Add(61 * time.Second)
	long := make([]rune, 400)
	for i := range long {
		long[i] = 'x'
	}
	p.Send("t", string(long), "agent1")
	got := r.wait(t, 3)
	if len(got) != 3 || len([]rune(got[2][4])) > 161 {
		t.Fatalf("after the gap: %d pings, last len %d", len(got), len([]rune(got[len(got)-1][4])))
	}
}
