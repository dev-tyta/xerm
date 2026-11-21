package main

import (
	"fmt"
	"io"
	"os/exec"
	"path/filepath"
	"strings"

	"xerm/internal/notify"
)

func init() { commands["phone"] = phoneCmd }

const phoneUsage = `usage: xerm phone status        is the phone paired and reachable, and are pings on
       xerm phone devices       the KDE Connect devices xerm can see
       xerm phone on [ID]       ping the phone when an agent needs you or finishes (ID from "devices"; optional with one device)
       xerm phone off
       xerm phone test          send one test ping now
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
