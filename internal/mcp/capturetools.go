package mcp

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
)

func captureTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	target := map[string]any{"type": "string", "enum": []string{"xerm", "screen"}, "description": "xerm: only the xerm window (default). screen: the whole screen, with whatever else is open."}
	boolean := func(d string) map[string]any { return map[string]any{"type": "boolean", "description": d} }
	return []map[string]any{
		{"name": "capture_screenshot", "description": "Take a screenshot of the xerm window or the whole screen and save it as a PNG on the user's computer. Returns the file path; open it with your image reader to look at it, or use it in a demo. The user is asked once whether you may capture their screen.", "inputSchema": schema(map[string]any{"target": target})},
		{"name": "capture_record_start", "description": "Start a screen recording (MP4) of the xerm window or the whole screen, for demos and launch videos. It shows a red recording button in xerm the whole time and stops by itself after max_seconds (default 120, at most 300). Drive the app with the browser tools while it records, then call capture_record_stop.", "inputSchema": schema(map[string]any{"target": target, "max_seconds": map[string]any{"type": "integer"}, "microphone": boolean("also record the user's microphone (their voice)"), "computer_sound": boolean("also record the computer's sound")})},
		{"name": "capture_record_stop", "description": "Stop the screen recording and return the saved file path.", "inputSchema": schema(map[string]any{})},
		{"name": "capture_list", "description": "List the user's recent captures (newest first) with their paths, so a demo can reuse them.", "inputSchema": schema(map[string]any{"limit": map[string]any{"type": "integer"}})},
	}
}

func (s *Server) captureTool(name string, raw json.RawMessage) (string, error) {
	if s.Call == nil {
		return "", errors.New("xerm is not running")
	}
	var args map[string]any
	if len(raw) > 0 {
		_ = json.Unmarshal(raw, &args)
	}
	if args == nil {
		args = map[string]any{}
	}
	agent := os.Getenv("XERM_AGENT")
	if agent == "" {
		agent = "an agent"
	}
	res, err := s.Call("browser.call", map[string]any{"action": name, "args": args, "agent": agent, "session": os.Getenv("XERM_SESSION")})
	if err != nil {
		return "", err
	}
	var m map[string]any
	if json.Unmarshal(res, &m) == nil {
		var parts []string
		for _, k := range []string{"path", "seconds", "target", "note"} {
			if v, ok := m[k]; ok && v != "" {
				parts = append(parts, fmt.Sprintf("%s: %v", k, v))
			}
		}
		if files, ok := m["files"].([]any); ok {
			for _, f := range files {
				parts = append(parts, fmt.Sprint(f))
			}
		}
		if len(parts) > 0 {
			return strings.Join(parts, "\n"), nil
		}
	}
	return string(res), nil
}
