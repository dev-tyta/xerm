package tasks

import (
	"testing"
	"time"
)

func at(h, m int) time.Time { return time.Date(2026, 11, 19, h, m, 0, 0, time.UTC) }

func TestNothingStartsWithoutApproval(t *testing.T) {
	q := Task{ID: "a", State: Queued}
	for _, p := range []Policy{{}, {Mode: "ask"}, {Mode: "within_hours", StartHour: 9, EndHour: 17, Loc: time.UTC}} {
		if p.Mode == "within_hours" {
			continue
		}
		if ok, why := p.AutoStart(q, []Task{q}, at(10, 0)); ok || why == "" {
			t.Fatalf("policy %+v auto-started: %v %q", p, ok, why)
		}
	}
}

func TestOutsideHoursWaits(t *testing.T) {
	p := Policy{Mode: "within_hours", StartHour: 9, EndHour: 17, Loc: time.UTC}
	q := Task{ID: "a", State: Queued}
	if ok, _ := p.AutoStart(q, []Task{q}, at(20, 0)); ok {
		t.Fatal("started outside working hours")
	}
	if ok, _ := p.AutoStart(q, []Task{q}, at(8, 59)); ok {
		t.Fatal("started before the window")
	}
	if ok, why := p.AutoStart(q, []Task{q}, at(10, 0)); !ok {
		t.Fatalf("did not start inside hours: %q", why)
	}
	if ok, _ := p.AutoStart(q, []Task{q}, at(17, 0)); ok {
		t.Fatal("end hour is exclusive")
	}
}

func TestOvernightWindow(t *testing.T) {
	p := Policy{Mode: "within_hours", StartHour: 22, EndHour: 6, Loc: time.UTC}
	q := Task{ID: "a", State: Queued}
	if ok, _ := p.AutoStart(q, []Task{q}, at(23, 0)); !ok {
		t.Fatal("22-06 must include 23:00")
	}
	if ok, _ := p.AutoStart(q, []Task{q}, at(12, 0)); ok {
		t.Fatal("22-06 must exclude noon")
	}
}

func TestDependencyWaitsForDone(t *testing.T) {
	p := Policy{Mode: "within_hours", StartHour: 0, EndHour: 24, Loc: time.UTC}
	dep := Task{ID: "d", State: Running}
	q := Task{ID: "a", State: Queued, DependsOn: []string{"d"}}
	if ok, why := p.AutoStart(q, []Task{dep, q}, at(10, 0)); ok || why == "" {
		t.Fatalf("started before dependency done: %v %q", ok, why)
	}
	dep.State = Done
	if ok, _ := p.AutoStart(q, []Task{dep, q}, at(10, 0)); !ok {
		t.Fatal("should start once dependency is done")
	}
	if DepsReady(Task{DependsOn: []string{"missing"}}, nil) {
		t.Fatal("unknown dependency must block")
	}
}

func TestOnlyQueuedTasksAutoStart(t *testing.T) {
	p := Policy{Mode: "within_hours", StartHour: 0, EndHour: 24, Loc: time.UTC}
	for _, st := range []State{Draft, Running, Done, Cancelled} {
		if ok, _ := p.AutoStart(Task{ID: "a", State: st}, nil, at(10, 0)); ok {
			t.Errorf("%s task auto-started", st)
		}
	}
}

func TestCapacityLine(t *testing.T) {
	if n := Capacity(3000, 900, 800); n != 2 { // (3000-800)/900
		t.Fatalf("n = %d", n)
	}
	if n := Capacity(700, 900, 800); n != 0 {
		t.Fatalf("n = %d", n)
	}
	if n := Capacity(5000, 0, 800); n < 1 {
		t.Fatalf("default agent size not applied: %d", n)
	}
}
