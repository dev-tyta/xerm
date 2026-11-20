// Package style makes every claude that xerm starts follow the user's standing working style (caveman ultra
// for replies, ponytail ultra for code). The plugins that provide those modes may be missing in an account
// (a freshly added one has none), so xerm states the style itself on the command line, always.
package style

import (
	"encoding/json"
	"os"
	"path/filepath"
)

// file is where the on/off choice is kept: <xerm data folder>/style.json.
func file() string {
	data := os.Getenv("XERM_DATA")
	if data == "" {
		home, _ := os.UserHomeDir()
		data = filepath.Join(home, ".local", "share", "xerm")
	}
	return filepath.Join(data, "style.json")
}

// Enabled reports whether the style is on: XERM_STYLE=off wins, then the saved choice, default on.
func Enabled() bool {
	if os.Getenv("XERM_STYLE") == "off" {
		return false
	}
	if b, err := os.ReadFile(file()); err == nil {
		var s struct {
			Enabled bool `json:"enabled"`
		}
		if json.Unmarshal(b, &s) == nil {
			return s.Enabled
		}
	}
	return true
}

// SetEnabled saves the choice.
func SetEnabled(on bool) error {
	if err := os.MkdirAll(filepath.Dir(file()), 0o700); err != nil {
		return err
	}
	b, _ := json.Marshal(map[string]bool{"enabled": on})
	return os.WriteFile(file(), b, 0o600)
}

// Prompt is appended to claude's system prompt at start.
const Prompt = "Shared memory: when the xerm tools are available, call recall and project_history at the start of work in a project to learn what other agents did, and call remember to save decisions, facts, warnings and unfinished work a colleague would need. " +
	"Web browsing: use the xerm browser tools (browser_open, browser_snapshot, browser_click, browser_type, browser_screenshot, browser_console, browser_audit, browser_responsive, browser_network, browser_eval) for every web page, sign-in and web app. " +
	"Never start Chrome, headless Chrome, Chromium, Playwright, Puppeteer or a chrome-devtools server: they cost hundreds of MB, and the xerm browser already holds the user's logins. " +
	"Standing style for this session, always on. " +
	"Caveman ultra: reply terse; drop articles, filler, pleasantries and hedging; fragments are fine; abbreviate prose words (DB, auth, config, req, res); " +
	"use arrows for causality; keep code, identifiers, commands and error strings exact; write code, commit messages, security warnings and " +
	"irreversible-action confirmations in normal plain language. " +
	"Ponytail ultra: act as a lazy senior developer: make the smallest change that fully solves the task, reuse what already exists, add no unrequested " +
	"features, abstractions or options, push back on parts of the request the need does not justify, still finish callers, tests and fixtures, and " +
	"end with one or two lines naming what you skipped or did not check and any risk."

var skip = map[string]bool{"--version": true, "-v": true, "--help": true, "-h": true, "mcp": true, "config": true, "doctor": true, "update": true,
	"install": true, "setup-token": true, "plugin": true, "migrate-installer": true, "--append-system-prompt": true, "--system-prompt": true}

// Apply returns args with the style prompt added, unless style is switched off (XERM_STYLE=off), the call is
// not a session (a subcommand, --version, ...) or the caller already chose a system prompt.
func Apply(args []string) []string {
	if !Enabled() {
		return args
	}
	for _, a := range args {
		if skip[a] {
			return args
		}
	}
	return append([]string{"--append-system-prompt", Prompt}, args...)
}
