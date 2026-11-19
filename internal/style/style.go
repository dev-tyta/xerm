// Package style makes every claude that xerm starts follow the user's standing working style (caveman ultra
// for replies, ponytail ultra for code). The plugins that provide those modes may be missing in an account
// (a freshly added one has none), so xerm states the style itself on the command line, always.
package style

import "os"

// Prompt is appended to claude's system prompt at start.
const Prompt = "Standing style for this session, always on. " +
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
	if os.Getenv("XERM_STYLE") == "off" {
		return args
	}
	for _, a := range args {
		if skip[a] {
			return args
		}
	}
	return append([]string{"--append-system-prompt", Prompt}, args...)
}
