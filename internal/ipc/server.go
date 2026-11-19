package ipc

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"time"
)

// Serve listens on the Unix socket at path until ctx is cancelled. A stale socket file left by a
// crashed daemon is replaced; a live one makes Serve return ErrInUse.
func Serve(ctx context.Context, path string, src Source) error {
	if c, err := net.Dial("unix", path); err == nil {
		c.Close()
		return ErrInUse
	}
	_ = os.Remove(path)
	l, err := net.Listen("unix", path)
	if err != nil {
		return err
	}
	if err := os.Chmod(path, 0o600); err != nil {
		l.Close()
		return err
	}
	go func() {
		<-ctx.Done()
		l.Close()
	}()
	for {
		conn, err := l.Accept()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return err
		}
		go handle(ctx, conn, src)
	}
}

func send(conn net.Conn, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	_ = conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
	_, err = conn.Write(append(b, '\n'))
	return err
}

func handle(ctx context.Context, conn net.Conn, src Source) {
	defer conn.Close()
	sc := bufio.NewScanner(conn)
	sc.Buffer(make([]byte, 64<<10), 1<<20)
	for sc.Scan() {
		var req Request
		if err := json.Unmarshal(sc.Bytes(), &req); err != nil {
			_ = send(conn, map[string]string{"error": "bad request"})
			continue
		}
		switch req.Op {
		case "ping":
			_ = send(conn, map[string]bool{"ok": true})
		case "status":
			r, _ := src.Snapshot()
			if send(conn, r) != nil {
				return
			}
		case "subscribe":
			subscribe(ctx, conn, src)
			return
		default:
			h, ok := src.(Handler)
			if !ok {
				_ = send(conn, map[string]string{"error": "unknown op"})
				continue
			}
			res, err := safeHandle(h, req.Op, req.Args)
			if err != nil {
				_ = send(conn, map[string]string{"error": err.Error()})
				continue
			}
			_ = send(conn, map[string]any{"result": res})
		}
	}
}

// subscribe sends the current reply, then a new one whenever the source version changes
// (at most one per MinInterval) until the client goes away.
func subscribe(ctx context.Context, conn net.Conn, src Source) {
	r, ver := src.Snapshot()
	if send(conn, r) != nil {
		return
	}
	last := time.Now()
	tick := time.NewTicker(10 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
			r, v := src.Snapshot()
			if v == ver || time.Since(last) < MinInterval {
				continue
			}
			if send(conn, r) != nil {
				return
			}
			ver, last = v, time.Now()
		}
	}
}

// safeHandle runs an operation and turns a panic into an error, so one bad request or one odd piece of
// data can never take the whole daemon down.
func safeHandle(h Handler, op string, args json.RawMessage) (res any, err error) {
	defer func() {
		if r := recover(); r != nil {
			res, err = nil, fmt.Errorf("internal error in %s", op)
		}
	}()
	return h.Handle(op, args)
}
