package vpn

import (
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

type fakeProc struct {
	done chan struct{}
	once sync.Once
}

func (p *fakeProc) Kill() error           { p.once.Do(func() { close(p.done) }); return nil }
func (p *fakeProc) Done() <-chan struct{} { return p.done }

func manager(t *testing.T) (*Manager, *[][]string) {
	dir := t.TempDir()
	var calls [][]string
	m := &Manager{Dir: dir, TorBin: "/bin/tor", WireBin: "/bin/wireproxy", BootWait: 3 * time.Second}
	m.Ready = func(int) bool { return true }
	m.Run = func(name string, args []string, log string) (Proc, error) {
		calls = append(calls, append([]string{name}, args...))
		if strings.Contains(name, "tor") {
			_ = os.WriteFile(log, []byte("Bootstrapped 100% (done): Done\n"), 0o600)
		}
		return &fakeProc{done: make(chan struct{})}, nil
	}
	return m, &calls
}

func waitState(t *testing.T, m *Manager, want string) Status {
	for i := 0; i < 100; i++ {
		if s := m.Status(); s.State == want {
			return s
		}
		time.Sleep(30 * time.Millisecond)
	}
	t.Fatalf("state never became %q: %+v", want, m.Status())
	return Status{}
}

const wg = "[Interface]\nPrivateKey = AAAA\nAddress = 10.2.0.2/32\nDNS = 10.2.0.1\nPostUp = iptables -A x\n\n[Peer]\nPublicKey = BBBB\nEndpoint = 1.2.3.4:51820\nAllowedIPs = 0.0.0.0/0\n"

func TestTorConnectChoosesTheExitCountry(t *testing.T) {
	m, calls := manager(t)
	if err := m.Connect("tor:de"); err != nil {
		t.Fatal(err)
	}
	s := waitState(t, m, "on")
	if s.Port != torPort || s.Location != "tor:de" {
		t.Fatalf("status = %+v", s)
	}
	rc, _ := os.ReadFile(filepath.Join(m.Dir, "tor", "torrc"))
	for _, want := range []string{"SocksPort 127.0.0.1:19050", "ExitNodes {de}", "StrictNodes 1"} {
		if !strings.Contains(string(rc), want) {
			t.Fatalf("torrc missing %q:\n%s", want, rc)
		}
	}
	if len(*calls) != 1 || (*calls)[0][0] != "/bin/tor" {
		t.Fatalf("calls = %v", *calls)
	}
}

func TestWireGuardFileIsAddedChecklessSecretsStayPrivateAndPostUpIsDropped(t *testing.T) {
	m, calls := manager(t)
	src := filepath.Join(t.TempDir(), "us-nyc.conf")
	_ = os.WriteFile(src, []byte(wg), 0o644)
	loc, err := m.Add(src)
	if err != nil || loc.ID != "wg:us-nyc" || loc.Country != "us" {
		t.Fatalf("add = %+v %v", loc, err)
	}
	st, _ := os.Stat(filepath.Join(m.Dir, "wg", "us-nyc.conf"))
	if st.Mode().Perm() != 0o600 {
		t.Fatalf("config mode = %v", st.Mode().Perm())
	}
	if err := m.Connect("wg:us-nyc"); err != nil {
		t.Fatal(err)
	}
	s := waitState(t, m, "on")
	if s.Port != wgPort {
		t.Fatalf("port = %d", s.Port)
	}
	rc, _ := os.ReadFile(filepath.Join(m.Dir, "run", "wireproxy.conf"))
	if strings.Contains(string(rc), "PostUp") || !strings.Contains(string(rc), "[Socks5]") || !strings.Contains(string(rc), "BindAddress = 127.0.0.1:19051") {
		t.Fatalf("wireproxy config:\n%s", rc)
	}
	if (*calls)[0][0] != "/bin/wireproxy" {
		t.Fatalf("calls = %v", *calls)
	}
}

func TestBadFilesAndUnknownLocationsAreRefused(t *testing.T) {
	m, _ := manager(t)
	bad := filepath.Join(t.TempDir(), "notes.conf")
	_ = os.WriteFile(bad, []byte("hello"), 0o600)
	if _, err := m.Add(bad); err == nil {
		t.Fatal("a non-WireGuard file was accepted")
	}
	if err := m.Connect("wg:../../etc/passwd"); err == nil {
		t.Fatal("a path was accepted as a location")
	}
	if err := m.Remove("wg:../x"); err == nil {
		t.Fatal("remove accepted a path")
	}
}

func TestSwitchingReplacesTheOldConnectionAndDisconnectStops(t *testing.T) {
	m, _ := manager(t)
	if err := m.Connect("tor:us"); err != nil {
		t.Fatal(err)
	}
	waitState(t, m, "on")
	first := m.proc
	if err := m.Connect("tor:fr"); err != nil {
		t.Fatal(err)
	}
	s := waitState(t, m, "on")
	if s.Location != "tor:fr" {
		t.Fatalf("location = %s", s.Location)
	}
	select {
	case <-first.Done():
	default:
		t.Fatal("the old helper was left running")
	}
	m.Disconnect()
	if m.Status().State != "off" {
		t.Fatalf("state = %+v", m.Status())
	}
}

func TestAHelperThatDiesIsReportedAndMissingToolsExplained(t *testing.T) {
	m, _ := manager(t)
	m.Run = func(name string, args []string, log string) (Proc, error) {
		p := &fakeProc{done: make(chan struct{})}
		_ = os.WriteFile(log, []byte("[ERROR] could not parse the config\n"), 0o600)
		p.Kill()
		return p, nil
	}
	m.Ready = func(int) bool { return false }
	_ = m.Connect("tor:us")
	s := waitState(t, m, "failed")
	if !strings.Contains(s.Err, "could not parse") {
		t.Fatalf("err = %q", s.Err)
	}
	m.TorBin = ""
	if err := m.Connect("tor:us"); err == nil {
		t.Fatal("tor locations should not exist without tor")
	}
	if got := m.Locations(); len(got) != 0 {
		t.Fatalf("locations without helpers = %v", got)
	}
}

func TestExitInfoFallsBackWhenAServiceRefusesTheExit(t *testing.T) {
	bad := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("<html>blocked</html>")) }))
	defer bad.Close()
	good := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(`{"ip":"1.2.3.4","country_code":"DE","city":"Frankfurt","connection":{"org":"Example"}}`))
	}))
	defer good.Close()
	// a tiny SOCKS5 server that connects straight through, standing in for the helper
	ln, _ := net.Listen("tcp", "127.0.0.1:0")
	defer ln.Close()
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go socksPass(c)
		}
	}()
	m, _ := manager(t)
	m.st = Status{State: "on", Port: ln.Addr().(*net.TCPAddr).Port}
	m.CheckURLs = []string{bad.URL, good.URL}
	got, err := m.ExitInfo(context.Background())
	if err != nil || got["ip"] != "1.2.3.4" || got["country"] != "DE" || got["city"] != "Frankfurt" || got["org"] != "Example" {
		t.Fatalf("got %v %v", got, err)
	}
}

func socksPass(c net.Conn) {
	defer c.Close()
	buf := make([]byte, 262)
	c.Read(buf[:3])
	c.Write([]byte{5, 0})
	c.Read(buf[:5])
	n := int(buf[4])
	c.Read(buf[:n+2])
	host, port := string(buf[:n]), int(buf[n])<<8|int(buf[n+1])
	up, err := net.Dial("tcp", net.JoinHostPort(host, fmt.Sprint(port)))
	if err != nil {
		return
	}
	defer up.Close()
	c.Write([]byte{5, 0, 0, 1, 0, 0, 0, 0, 0, 0})
	go io.Copy(up, c)
	io.Copy(c, up)
}

func TestNordImportWritesOneConfigPerCountryAndKeepsTheTokenOut(t *testing.T) {
	var gotAuth string
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/v1/users/services/credentials":
			u, p, _ := r.BasicAuth()
			gotAuth = u + ":" + p
			if p != "tok-0123456789abcdefghij" {
				w.WriteHeader(401)
				return
			}
			w.Write([]byte(`{"nordlynx_private_key":"PRIVKEY="}`))
		case r.URL.Path == "/v1/servers/countries":
			w.Write([]byte(`[{"id":81,"code":"DE"},{"id":228,"code":"US"},{"id":999,"code":"ZZ"}]`))
		case r.URL.Path == "/v1/servers/recommendations":
			w.Write([]byte(`[{"station":"5.6.7.8","hostname":"de1.nordvpn.com","technologies":[{"identifier":"wireguard_udp","metadata":[{"name":"public_key","value":"SERVERPUB="}]}]}]`))
		}
	}))
	defer api.Close()
	m, _ := manager(t)
	m.NordURL = api.URL
	if _, err := m.ImportNord(context.Background(), "short"); err == nil {
		t.Fatal("a token that cannot be real was sent")
	}
	if _, err := m.ImportNord(context.Background(), "wrong-0123456789abcdefghij"); err == nil || !strings.Contains(err.Error(), "did not accept") {
		t.Fatalf("err = %v", err)
	}
	n, err := m.ImportNord(context.Background(), "tok-0123456789abcdefghij")
	if err != nil || n != 2 || gotAuth != "token:tok-0123456789abcdefghij" {
		t.Fatalf("n=%d err=%v auth=%q", n, err, gotAuth)
	}
	b, _ := os.ReadFile(filepath.Join(m.Dir, "wg", "nord-de.conf"))
	for _, want := range []string{"PrivateKey = PRIVKEY=", "PublicKey = SERVERPUB=", "Endpoint = 5.6.7.8:51820", "AllowedIPs = 0.0.0.0/0"} {
		if !strings.Contains(string(b), want) {
			t.Fatalf("config missing %q:\n%s", want, b)
		}
	}
	st, _ := os.Stat(filepath.Join(m.Dir, "wg", "nord-de.conf"))
	if st.Mode().Perm() != 0o600 || strings.Contains(string(b), "tok-0123456789") {
		t.Fatalf("mode %v or the token leaked", st.Mode().Perm())
	}
	var names []string
	for _, l := range m.Locations() {
		if l.Kind == "wg" {
			names = append(names, l.Name+":"+l.Country)
		}
	}
	if strings.Join(names, ",") != "NordVPN Germany:de,NordVPN United States:us" {
		t.Fatalf("locations = %v", names)
	}
}
