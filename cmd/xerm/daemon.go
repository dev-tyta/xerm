package main

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"

	"xerm/internal/daemon"
	"xerm/internal/ipc"
	"xerm/internal/store"
	"xerm/internal/sysmon"
)

func init() { commands["daemon"] = daemonCmd }

func daemonCmd(args []string, out, errw io.Writer) int {
	home, _ := os.UserHomeDir()
	projects := os.Getenv("XERM_PROJECTS")
	if projects == "" {
		projects = filepath.Join(home, ".claude", "projects")
	}
	dropins := os.Getenv("XERM_DROPINS")
	if dropins == "" {
		dropins = filepath.Join(home, ".agent-tracker")
	}
	d := &daemon.Daemon{Store: store.New(projects, dropins), Sys: sysmon.New(), Hours: 12}
	configureDaemon(d, home)

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	go d.Run(ctx)
	fmt.Fprintln(out, "xerm daemon listening on", ipc.DefaultSocket())
	if err := ipc.Serve(ctx, ipc.DefaultSocket(), d); err != nil {
		fmt.Fprintln(errw, "xerm daemon:", err)
		return 1
	}
	return 0
}

// configureDaemon is extended by later tasks (notifications, usage warnings).
var configureDaemon = func(d *daemon.Daemon, home string) {}
