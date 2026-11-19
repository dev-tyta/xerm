package session

import "testing"

func TestStatusWorkingWaitingDoneIdle(t *testing.T) {
	const now = 10_000.0
	cases := []struct {
		name string
		s    Session
		want Status
	}{
		{"pending 5s", Session{Turn: "working", LastTS: now - 5, Pending: &Pending{TS: now - 5}}, Working},
		{"pending 25s", Session{Turn: "working", LastTS: now - 25, Pending: &Pending{TS: now - 25}}, Waiting},
		{"pending exactly 20s", Session{Turn: "working", LastTS: now - 20, Pending: &Pending{TS: now - 20}}, Waiting},
		{"end of turn", Session{Turn: "done", LastTS: now - 3000}, Done},
		{"working but silent 130s", Session{Turn: "working", LastTS: now - 130}, Waiting},
		{"working and fresh", Session{Turn: "working", LastTS: now - 30}, Working},
		{"no turn yet", Session{LastTS: now - 30}, Idle},
	}
	for _, c := range cases {
		if got := StatusOf(&c.s, now); got != c.want {
			t.Errorf("%s: got %s want %s", c.name, got, c.want)
		}
	}
}
