package main

import (
	"bufio"
	"context"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"strings"
	"time"

	"xerm/internal/ipc"
	"xerm/internal/waka"
)

func init() { commands["waka"] = wakaCmd }

const wakaUsage = `usage: xerm waka login --client-id ID [--port 52341]   (secret from $XERM_WAKA_SECRET or the first stdin line)
       xerm waka status
       xerm waka set-key [KEY]      WakaTime API key (or read from stdin)
       xerm waka set-token [TOKEN]  OAuth token for private leaderboards (or read from stdin)
`

func wakaCmd(args []string, out, errw io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(errw, wakaUsage)
		return 2
	}
	if args[0] == "login" {
		return wakaLogin(args[1:], out, errw)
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

func wakaLogin(args []string, out, errw io.Writer) int {
	id, port := "", "52341"
	for i := 0; i+1 < len(args); i++ {
		switch args[i] {
		case "--client-id":
			id = args[i+1]
		case "--port":
			port = args[i+1]
		}
	}
	secret := os.Getenv("XERM_WAKA_SECRET")
	if secret == "" {
		if line, _ := bufio.NewReader(stdin).ReadString('\n'); strings.TrimSpace(line) != "" {
			secret = strings.TrimSpace(line)
		}
	}
	if id == "" || secret == "" {
		fmt.Fprintln(errw, "xerm: --client-id and the client secret are needed (create an app at wakatime.com/apps; its redirect URL must be http://127.0.0.1:"+port+"/callback)")
		return 2
	}
	app := waka.OAuthApp{ClientID: id, ClientSecret: secret, Redirect: "http://127.0.0.1:" + port + "/callback"}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
	defer cancel()
	open := func(u string) error {
		fmt.Fprintln(out, "Opening your browser to approve access. If it does not open, visit:\n"+u)
		_ = exec.Command("xdg-open", u).Start()
		return nil
	}
	tok, err := waka.Login(ctx, &http.Client{Timeout: 15 * time.Second}, waka.DefaultBase[:strings.Index(waka.DefaultBase, "/api")], app, open)
	if err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	c, err := ipc.Dial(ipc.DefaultSocket())
	if err != nil {
		fmt.Fprintln(errw, "xerm daemon is not running; start it and run the login again")
		return 1
	}
	defer c.Close()
	if _, err := c.Call("waka.set", map[string]string{"token": tok.Access}); err != nil {
		fmt.Fprintln(errw, "xerm:", err)
		return 1
	}
	fmt.Fprintln(out, "Signed in. The private leaderboard now appears under Hours.")
	return 0
}
