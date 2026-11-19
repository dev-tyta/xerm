package main

import (
	"bufio"
	"fmt"
	"io"
	"strings"

	"xerm/internal/ipc"
)

func init() { commands["waka"] = wakaCmd }

const wakaUsage = `usage: xerm waka status
       xerm waka set-key [KEY]      WakaTime API key (or read from stdin)
       xerm waka set-token [TOKEN]  OAuth token for private leaderboards (or read from stdin)
`

func wakaCmd(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(errw, wakaUsage)
		return 2
	}
	field := map[string]string{"set-key": "api_key", "set-token": "token"}[args[0]]
	if args[0] != "status" && field == "" {
		fmt.Fprint(errw, wakaUsage)
		return 2
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm daemon is not running (start it: xerm daemon)")
		return 1
	}
	defer c.Close()
	op, payload := "waka.status", any(nil)
	if field != "" {
		val := ""
		if len(args) > 1 {
			val = args[1]
		} else if line, err := bufio.NewReader(stdin).ReadString('\n'); err == nil || line != "" {
			val = strings.TrimSpace(line)
		}
		if val == "" {
			fmt.Fprintln(errw, "xerm: no value given")
			return 2
		}
		op, payload = "waka.set", map[string]string{field: val}
	}
	raw, err := c.Call(op, payload)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	fmt.Fprintln(out, string(raw))
	return 0
}
