package main

import "testing"

func TestSessionKind(t *testing.T) {
	env := func(kv map[string]string) func(string) string { return func(k string) string { return kv[k] } }
	for _, c := range []struct {
		name string
		env  map[string]string
		want string
	}{
		{"x11 session", map[string]string{"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, "x11"},
		{"wayland session with xwayland", map[string]string{"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":1"}, "wayland"},
		{"type in capitals", map[string]string{"XDG_SESSION_TYPE": "Wayland"}, "wayland"},
		{"no type, wayland socket", map[string]string{"WAYLAND_DISPLAY": "wayland-0"}, "wayland"},
		{"no type, only DISPLAY", map[string]string{"DISPLAY": ":0"}, "x11"},
		{"tty type falls back to the display variables", map[string]string{"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, "x11"},
		{"nothing", map[string]string{}, ""},
	} {
		if got := sessionKind(env(c.env)); got != c.want {
			t.Errorf("%s: got %q, want %q", c.name, got, c.want)
		}
	}
}
