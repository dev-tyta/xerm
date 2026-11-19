package main

import (
	"fmt"
	"io"
	"os"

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
	if err := (&mcp.Server{Root: root}).Serve(os.Stdin, out); err != nil {
		fmt.Fprintln(errw, "xerm mcp:", err)
		return 1
	}
	return 0
}
