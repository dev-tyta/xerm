package mcp

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
)

const imagePrefix = "data:image/png;base64,"

func browserTools() []map[string]any {
	schema := func(props map[string]any, req ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": req}
	}
	num := map[string]any{"type": "integer"}
	return []map[string]any{
		{"name": "browser_open", "description": "Open a web page in the user's xerm browser (their logins are there) and wait for it to load. Works in the background (the xerm window must be running); the user is asked once whether you may use it.", "inputSchema": schema(map[string]any{"url": str("address, e.g. https://example.com or localhost:5173"), "new_tab": map[string]any{"type": "boolean", "description": "open in a new tab (default true)"}}, "url")},
		{"name": "browser_snapshot", "description": "Read the current page: its title, address, a numbered list of the controls you can use (links, buttons, fields) and its visible text. Take a new snapshot after every action that changes the page; the numbers belong to the latest snapshot.", "inputSchema": schema(map[string]any{"limit": num, "text": map[string]any{"type": "integer", "description": "max characters of page text (default 3000)"}})},
		{"name": "browser_click", "description": "Click a control by its number from the latest browser_snapshot.", "inputSchema": schema(map[string]any{"ref": num}, "ref")},
		{"name": "browser_type", "description": "Type text into a field by its number from the latest browser_snapshot. submit=true presses Enter afterwards.", "inputSchema": schema(map[string]any{"ref": num, "text": str("the text"), "submit": map[string]any{"type": "boolean"}}, "ref", "text")},
		{"name": "browser_press", "description": "Press a key on the focused element (Enter, Escape, Tab, ArrowDown, ...).", "inputSchema": schema(map[string]any{"key": str("key name")}, "key")},
		{"name": "browser_scroll", "description": "Scroll the page down (positive) or up (negative) by pixels.", "inputSchema": schema(map[string]any{"dy": num}, "dy")},
		{"name": "browser_wait", "description": "Wait until some text appears on the page (up to 30 s), or just wait a number of seconds.", "inputSchema": schema(map[string]any{"text": str("text to wait for"), "seconds": num})},
		{"name": "browser_screenshot", "description": "A screenshot of the current tab: what is visible, or the whole page with full=true.", "inputSchema": schema(map[string]any{"full": map[string]any{"type": "boolean"}})},
		{"name": "browser_viewport", "description": "Show the current tab at a device size so its responsive styles apply: preset phone (390x844), tablet (820x1180), laptop (1280x800), fit (the whole window), or width and height. Take a screenshot or run browser_audit afterwards.", "inputSchema": schema(map[string]any{"preset": str("phone, tablet, laptop or fit"), "width": num, "height": num})},
		{"name": "browser_responsive", "description": "Review the current page at phone, tablet and laptop width in one call: sideways overflow, tiny tap targets and broken images at each size. Restores the window size afterwards.", "inputSchema": schema(map[string]any{})},
		{"name": "browser_network", "description": "The requests the current page made: status, time and size, failures and slow ones first. Use problems_only=true to list only failed (4xx/5xx, network errors) and slow ones.", "inputSchema": schema(map[string]any{"problems_only": map[string]any{"type": "boolean"}, "slow_ms": num})},
		{"name": "browser_navigate", "description": "Go back, forward or reload in the current tab.", "inputSchema": schema(map[string]any{"to": str("back, forward or reload")}, "to")},
		{"name": "browser_tabs", "description": "List the open tabs (index, title, address, which one is current).", "inputSchema": schema(map[string]any{})},
		{"name": "browser_switch_tab", "description": "Make another tab the current one.", "inputSchema": schema(map[string]any{"index": num}, "index")},
		{"name": "browser_close_tab", "description": "Close a tab (the current one when no index is given).", "inputSchema": schema(map[string]any{"index": num})},
		{"name": "browser_console", "description": "Errors, warnings and files that failed to load on the current page since you last asked (the log is cleared on each read). Use it first when reviewing a front end.", "inputSchema": schema(map[string]any{})},
		{"name": "browser_audit", "description": "A quick front-end review of the current page: sideways overflow, images without alt text or that failed, controls without a name, fields without a label, low text contrast, tiny tap targets, missing title, lang or viewport. Lists each issue with the element it is on.", "inputSchema": schema(map[string]any{})},
		{"name": "browser_eval", "description": "Run a JavaScript expression in the page and return its value as text. Use it to read something the snapshot does not show.", "inputSchema": schema(map[string]any{"script": str("a JavaScript expression")}, "script")},
	}
}

var browserActions = map[string]string{
	"browser_open": "open", "browser_snapshot": "snapshot", "browser_click": "click", "browser_type": "type", "browser_press": "press",
	"browser_scroll": "scroll", "browser_wait": "wait", "browser_screenshot": "screenshot", "browser_tabs": "tabs",
	"browser_switch_tab": "switch", "browser_close_tab": "close", "browser_eval": "eval", "browser_console": "console", "browser_audit": "audit", "browser_viewport": "viewport", "browser_responsive": "responsive", "browser_network": "network",
}

func (s *Server) browserTool(name string, raw json.RawMessage) (string, error) {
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
	action := browserActions[name]
	if name == "browser_navigate" {
		to, _ := args["to"].(string)
		if to != "back" && to != "forward" && to != "reload" {
			return "", errors.New("to must be back, forward or reload")
		}
		action, args = to, map[string]any{}
	}
	agent := os.Getenv("XERM_AGENT")
	if agent == "" {
		agent = "an agent"
	}
	res, err := s.Call("browser.call", map[string]any{"action": action, "args": args, "agent": agent, "session": os.Getenv("XERM_SESSION")})
	if err != nil {
		return "", err
	}
	var asText string
	if json.Unmarshal(res, &asText) == nil {
		return asText, nil
	}
	if action == "screenshot" {
		var r struct {
			PNG           string `json:"png"`
			Width, Height int
		}
		if json.Unmarshal(res, &r) == nil && r.PNG != "" {
			return imagePrefix + r.PNG, nil
		}
	}
	if action == "tabs" {
		var rows []map[string]any
		if json.Unmarshal(res, &rows) == nil {
			var b strings.Builder
			for _, t := range rows {
				cur := " "
				if c, _ := t["current"].(bool); c {
					cur = "*"
				}
				fmt.Fprintf(&b, "%s [%v] %v  %v\n", cur, t["index"], t["title"], t["url"])
			}
			if b.Len() == 0 {
				return "no tabs are open", nil
			}
			return b.String(), nil
		}
	}
	var m map[string]any
	if json.Unmarshal(res, &m) == nil {
		var parts []string
		for _, k := range []string{"url", "title", "found", "scrollY", "ok"} {
			if v, ok := m[k]; ok {
				parts = append(parts, fmt.Sprintf("%s: %v", k, v))
			}
		}
		if len(parts) > 0 {
			return strings.Join(parts, "\n"), nil
		}
	}
	return string(res), nil
}
