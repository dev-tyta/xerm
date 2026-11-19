// Command xerm is the single binary behind the xerm agent command center:
// the daemon, the status/doctor/handoff CLI, and the status-line usage tap.
package main

import (
	"fmt"
	"io"
	"os"
	"sort"
)

type command func(args []string, out, errw io.Writer) int

// commands is filled by init() functions in the files that implement each subcommand.
var commands = map[string]command{}

const usageText = `xerm - agent command center

Usage:
  xerm daemon             run the background service
  xerm status [--short]   show agents (needs the daemon)
  xerm doctor             check the installation
  xerm handoff <id|project> [--write]
  xerm tap [--chain CMD]  status-line usage tap (reads JSON on stdin)
  xerm task add|list|queue|approve|cancel   manage the task queue
  xerm hours [--csv|--md]    this week's agent time by project
  xerm report [--week|--date D]    what your agents did, as Markdown
  xerm cutover --check|--apply|--rollback   switch from the old Sublime dashboard
  xerm waka status|set-key|set-token   WakaTime credentials
  xerm claude [args]       start claude under the xerm account, linkable by xerm
  xerm shell-init [install|uninstall]   make claude in your terminal do the same
  xerm mcp [--root DIR]    file-graph tools for agents (MCP over stdio)
  xerm focus [--agent ID] raise the window (starts xerm-ui if needed)
  xerm waka status|set-key|set-token   WakaTime credentials
  xerm claude [args]       start claude under the xerm account, linkable by xerm
  xerm shell-init [install|uninstall]   make claude in your terminal do the same
  xerm mcp [--root DIR]    file-graph tools for agents (MCP over stdio)
  xerm focus [--agent ID] raise the window (starts xerm-ui if needed)
`

func run(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(out, usageText)
		return 0
	}
	cmd, ok := commands[args[0]]
	if !ok {
		names := make([]string, 0, len(commands))
		for n := range commands {
			names = append(names, n)
		}
		sort.Strings(names)
		fmt.Fprintf(errw, "unknown command %q (known: %v)\n", args[0], names)
		return 2
	}
	return cmd(args[1:], out, errw)
}

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}
