package vpn

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"strconv"
)

func jsonDecode(r io.Reader, v any) error { return json.NewDecoder(io.LimitReader(r, 1<<20)).Decode(v) }

// socksDialer returns a DialContext that connects through a local SOCKS5 proxy without authentication (CONNECT, domain names
// resolved by the proxy, so lookups do not leak).
func socksDialer(proxy string) func(ctx context.Context, network, addr string) (net.Conn, error) {
	return func(ctx context.Context, network, addr string) (net.Conn, error) {
		var d net.Dialer
		c, err := d.DialContext(ctx, "tcp", proxy)
		if err != nil {
			return nil, err
		}
		fail := func(e error) (net.Conn, error) { c.Close(); return nil, e }
		if _, err := c.Write([]byte{5, 1, 0}); err != nil {
			return fail(err)
		}
		buf := make([]byte, 2)
		if _, err := io.ReadFull(c, buf); err != nil || buf[0] != 5 || buf[1] != 0 {
			return fail(errors.New("the local proxy refused the handshake"))
		}
		host, portStr, err := net.SplitHostPort(addr)
		if err != nil {
			return fail(err)
		}
		port, _ := strconv.Atoi(portStr)
		req := []byte{5, 1, 0, 3, byte(len(host))}
		req = append(req, host...)
		req = append(req, byte(port>>8), byte(port))
		if _, err := c.Write(req); err != nil {
			return fail(err)
		}
		head := make([]byte, 4)
		if _, err := io.ReadFull(c, head); err != nil || head[0] != 5 || head[1] != 0 {
			return fail(errors.New("the proxy could not reach the site"))
		}
		var skip int
		switch head[3] {
		case 1:
			skip = 4 + 2
		case 4:
			skip = 16 + 2
		case 3:
			l := make([]byte, 1)
			if _, err := io.ReadFull(c, l); err != nil {
				return fail(err)
			}
			skip = int(l[0]) + 2
		}
		if _, err := io.ReadFull(c, make([]byte, skip)); err != nil {
			return fail(err)
		}
		return c, nil
	}
}
