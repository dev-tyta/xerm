package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"

	"xerm/internal/ipc"
	"xerm/internal/mcp"
)

func init() { commands["mcp"] = mcpCmd }

// mcpCmd runs the graph MCP server on stdin/stdout for the project in the current folder (or --root DIR).
func mcpCmd(args []string, out, errw io.Writer) int {
	root, _ := os.Getwd()
	for i := 0; i < len(args); i++ {
		if args[i] == "--root" && i+1 < len(args) {
			root = args[i+1]
		}
	}
	srv := &mcp.Server{Root: root, Call: func(op string, a any) (json.RawMessage, error) {
		c, err := ipc.Dial(ipc.DefaultSocket())
		if err != nil {
			return nil, errors.New("the xerm daemon is not running")
		}
		defer c.Close()
		return c.Call(op, a)
	}}
	if err := srv.Serve(os.Stdin, out); err != nil {
		fmt.Fprintln(errw, "xerm mcp:", err)
		return 1
	}
	return 0
}
