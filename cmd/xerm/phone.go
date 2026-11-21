package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/notify"
)

func init() { commands["phone"] = phoneCmd }

const phoneUsage = `usage: xerm phone status        is the phone paired and reachable, and are pings on
       xerm phone devices       the KDE Connect devices xerm can see
       xerm phone on [ID]       ping the phone when an agent needs you or finishes (ID from "devices"; optional with one device)
       xerm phone off
       xerm phone test          send one test ping now

       xerm phone web on|off    the phone page: see every agent, approve safe prompts, send a prompt after a confirm tap
       xerm phone web status    is it running, where, and how many phones are paired
       xerm phone pair          show a one-time code to type on the phone (valid 5 minutes)
       xerm phone revoke        forget every paired phone
       xerm phone https on|off|status   serve the phone page over https on your tailnet (needs Tailscale, with HTTPS enabled once in its admin page)
`

func phonePath() string { return filepath.Join(dataDir(), "phone.json") }

// kdeDevices lists reachable KDE Connect devices as "id name" lines.
func kdeDevices() ([]string, error) {
	out, err := exec.Command("kdeconnect-cli", "--list-available", "--id-name-only").Output()
	if err != nil {
		return nil, err
	}
	var lines []string
	for _, l := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		if l = strings.TrimSpace(l); l != "" {
			lines = append(lines, l)
		}
	}
	return lines, nil
}

func phoneCmd(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(errw, phoneUsage)
		return 2
	}
	if args[0] == "https" {
		return phoneHTTPS(args[1:], out, errw)
	}
	if args[0] == "web" || args[0] == "pair" || args[0] == "revoke" {
		return phoneWebCmd(args, out, errw)
	}
	c := notify.LoadPhone(phonePath())
	switch args[0] {
	case "devices":
		d, err := kdeDevices()
		if err != nil {
			fmt.Fprintln(errw, "KDE Connect is not available:", err)
			return 1
		}
		for _, l := range d {
			fmt.Fprintln(out, l)
		}
		return 0
	case "status":
		d, err := kdeDevices()
		state := "off"
		if c.Enabled {
			state = "on"
		}
		fmt.Fprintf(out, "pings: %s, device: %q\n", state, c.Device)
		if err != nil {
			fmt.Fprintln(out, "KDE Connect: not available")
		} else {
			fmt.Fprintf(out, "reachable now: %d\n", len(d))
		}
		return 0
	case "off":
		c.Enabled = false
		return savePhone(c, out, errw, "pings are off")
	case "on":
		if len(args) > 1 {
			c.Device = args[1]
		}
		if c.Device == "" {
			d, err := kdeDevices()
			if err != nil || len(d) != 1 {
				fmt.Fprintln(errw, "give the device id: xerm phone on ID (see: xerm phone devices)")
				return 2
			}
			c.Device = strings.Fields(d[0])[0]
		}
		c.Enabled = true
		return savePhone(c, out, errw, "pings are on for "+c.Device)
	case "test":
		if c.Device == "" {
			fmt.Fprintln(errw, "no device chosen: xerm phone on [ID]")
			return 2
		}
		if err := exec.Command("kdeconnect-cli", "-d", c.Device, "--ping-msg", "xerm: test ping").Run(); err != nil {
			fmt.Fprintln(errw, "the ping failed:", err)
			return 1
		}
		fmt.Fprintln(out, "sent")
		return 0
	}
	fmt.Fprint(errw, phoneUsage)
	return 2
}

func savePhone(c notify.PhoneConfig, out, errw io.Writer, msg string) int {
	if err := notify.SavePhone(phonePath(), c); err != nil {
		fmt.Fprintln(errw, err)
		return 1
	}
	fmt.Fprintln(out, msg)
	return 0
}

func phoneWebCmd(args []string, out, errw io.Writer) int {
	op, payload := "phone.status", any(nil)
	switch {
	case args[0] == "pair":
		op = "phone.pair"
	case args[0] == "revoke":
		op = "phone.revoke"
	case len(args) > 1 && args[1] == "on":
		op, payload = "phone.web", map[string]any{"on": true}
	case len(args) > 1 && args[1] == "off":
		op, payload = "phone.web", map[string]any{"on": false}
	case len(args) > 1 && args[1] == "status":
	default:
		fmt.Fprint(errw, phoneUsage)
		return 2
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm: the daemon is not running")
		return 1
	}
	defer c.Close()
	raw, err := c.Call(op, payload)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	var m map[string]any
	json.Unmarshal(raw, &m)
	switch op {
	case "phone.pair":
		fmt.Fprintf(out, "code: %v   (type it on the phone; works once, for 5 minutes)\n", m["code"])
		for _, a := range asStrings(m["addrs"]) {
			fmt.Fprintf(out, "open on the phone: http://%s/\n", a)
		}
	case "phone.revoke":
		fmt.Fprintf(out, "forgot %v phone(s)\n", m["revoked"])
	default:
		fmt.Fprintf(out, "running: %v   paired phones: %v\n", m["running"], m["paired"])
		for _, a := range asStrings(m["addrs"]) {
			fmt.Fprintf(out, "listening on: %s\n", a)
		}
		if len(asStrings(m["addrs"])) < 2 {
			fmt.Fprintln(out, "only this computer can reach it: install Tailscale on the laptop and the phone to use it away from home (tailscale.com/download)")
		}
	}
	return 0
}

func asStrings(v any) []string {
	var out []string
	if l, ok := v.([]any); ok {
		for _, x := range l {
			if s, ok := x.(string); ok {
				out = append(out, s)
			}
		}
	}
	return out
}

// phoneHTTPS puts Tailscale's own https front (a real certificate for your machine's tailnet name) in front of the phone page, which
// lets the phone show system notifications and install the page. The page itself still listens only on loopback and the tailnet.
func phoneHTTPS(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(errw, phoneUsage)
		return 2
	}
	run := func(a ...string) (string, error) {
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		defer cancel()
		b, err := exec.CommandContext(ctx, "tailscale", a...).CombinedOutput()
		return string(b), err
	}
	switch args[0] {
	case "on":
		o, err := run("serve", "--bg", "--https=443", "http://127.0.0.1:8787")
		if err != nil || strings.Contains(o, "not enabled") {
			fmt.Fprintln(errw, strings.TrimSpace(o))
			fmt.Fprintln(errw, "Open the link above once (it enables Serve for your tailnet), then run this again.")
			return 1
		}
		fmt.Fprintln(out, strings.TrimSpace(o))
		return 0
	case "off":
		o, err := run("serve", "--https=443", "off")
		fmt.Fprintln(out, strings.TrimSpace(o))
		if err != nil {
			return 1
		}
		return 0
	case "status":
		o, _ := run("serve", "status")
		fmt.Fprintln(out, strings.TrimSpace(o))
		return 0
	}
	fmt.Fprint(errw, phoneUsage)
	return 2
}
