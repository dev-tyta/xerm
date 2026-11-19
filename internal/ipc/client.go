package ipc

import (
	"bufio"
	"encoding/json"
	"net"
	"time"
)

// Client talks to the daemon over the Unix socket.
type Client struct {
	conn net.Conn
	r    *bufio.Reader
}

// Dial connects to the daemon at path.
func Dial(path string) (*Client, error) {
	conn, err := net.DialTimeout("unix", path, 2*time.Second)
	if err != nil {
		return nil, err
	}
	return &Client{conn: conn, r: bufio.NewReaderSize(conn, 1<<20)}, nil
}

// Close closes the connection.
func (c *Client) Close() error { return c.conn.Close() }

func (c *Client) readReply() (Reply, error) {
	line, err := c.r.ReadBytes('\n')
	if err != nil {
		return Reply{}, err
	}
	var rep Reply
	err = json.Unmarshal(line, &rep)
	return rep, err
}

// Status asks for the current state once.
func (c *Client) Status() (Reply, error) {
	if err := send(c.conn, Request{Op: "status"}); err != nil {
		return Reply{}, err
	}
	_ = c.conn.SetReadDeadline(time.Now().Add(5 * time.Second))
	return c.readReply()
}

// Subscribe asks for the current state and every later change. The channel closes when the
// connection ends. Use a dedicated Client for it.
func (c *Client) Subscribe() (<-chan Reply, error) {
	if err := send(c.conn, Request{Op: "subscribe"}); err != nil {
		return nil, err
	}
	ch := make(chan Reply, 1)
	go func() {
		defer close(ch)
		for {
			rep, err := c.readReply()
			if err != nil {
				return
			}
			ch <- rep
		}
	}()
	return ch, nil
}
