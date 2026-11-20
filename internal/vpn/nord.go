package vpn

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

// NordBase is NordVPN's public API.
const NordBase = "https://api.nordvpn.com"

// nordWanted are the countries added: the same list Tor offers, so the two line up.
func nordWanted() []string {
	var out []string
	for _, l := range torCountries {
		out = append(out, l.Country)
	}
	return out
}

func countryName(code string) string {
	for _, l := range torCountries {
		if l.Country == code {
			return l.Name
		}
	}
	return strings.ToUpper(code)
}

type nordServer struct {
	Station      string `json:"station"`
	Hostname     string `json:"hostname"`
	Technologies []struct {
		Identifier string `json:"identifier"`
		Metadata   []struct {
			Name  string `json:"name"`
			Value string `json:"value"`
		} `json:"metadata"`
	} `json:"technologies"`
}

func (s nordServer) publicKey() string {
	for _, t := range s.Technologies {
		if t.Identifier != "wireguard_udp" {
			continue
		}
		for _, m := range t.Metadata {
			if m.Name == "public_key" {
				return m.Value
			}
		}
	}
	return ""
}

func nordGet(ctx context.Context, cl *http.Client, rawURL, token string, out any) error {
	req, _ := http.NewRequestWithContext(ctx, "GET", rawURL, nil)
	req.Header.Set("Accept", "application/json")
	if token != "" {
		req.SetBasicAuth("token", token)
	}
	resp, err := cl.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode == 401 || resp.StatusCode == 403 {
		return errors.New("NordVPN did not accept that access token")
	}
	if resp.StatusCode != 200 {
		return fmt.Errorf("NordVPN answered %d", resp.StatusCode)
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 4<<20)).Decode(out)
}

// ImportNord turns a NordVPN access token into WireGuard locations: it asks NordVPN for your WireGuard key and for a recommended
// server in each country, and writes one configuration per country (nord-<cc>.conf, readable only by you). The token is used for
// those requests only; it is never stored or logged. Returns how many locations were added.
func (m *Manager) ImportNord(ctx context.Context, token string) (int, error) {
	token = strings.TrimSpace(token)
	if len(token) < 20 || len(token) > 200 || strings.ContainsAny(token, " \n\t") {
		return 0, errors.New("that does not look like a NordVPN access token (get one in your Nord Account, under NordVPN, Access token)")
	}
	base := m.NordURL
	if base == "" {
		base = NordBase
	}
	cl := &http.Client{Timeout: 25 * time.Second}
	var creds struct {
		Key string `json:"nordlynx_private_key"`
	}
	if err := nordGet(ctx, cl, base+"/v1/users/services/credentials", token, &creds); err != nil {
		return 0, err
	}
	if creds.Key == "" {
		return 0, errors.New("NordVPN gave no WireGuard key for this account")
	}
	var countries []struct {
		ID   int    `json:"id"`
		Code string `json:"code"`
	}
	if err := nordGet(ctx, cl, base+"/v1/servers/countries", "", &countries); err != nil {
		return 0, err
	}
	idOf := map[string]int{}
	for _, c := range countries {
		idOf[strings.ToLower(c.Code)] = c.ID
	}
	dir := filepath.Join(m.Dir, "wg")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return 0, err
	}
	var mu sync.Mutex
	added := 0
	sem := make(chan struct{}, 4)
	var wg sync.WaitGroup
	for _, code := range nordWanted() {
		id, ok := idOf[code]
		if !ok {
			continue
		}
		wg.Add(1)
		sem <- struct{}{}
		go func(code string, id int) {
			defer wg.Done()
			defer func() { <-sem }()
			q := url.Values{}
			q.Set("filters[country_id]", fmt.Sprint(id))
			q.Set("filters[servers_technologies][identifier]", "wireguard_udp")
			q.Set("limit", "1")
			var servers []nordServer
			if err := nordGet(ctx, cl, base+"/v1/servers/recommendations?"+q.Encode(), "", &servers); err != nil || len(servers) == 0 {
				return
			}
			s := servers[0]
			pub := s.publicKey()
			if pub == "" || s.Station == "" {
				return
			}
			conf := fmt.Sprintf("[Interface]\nPrivateKey = %s\nAddress = 10.5.0.2/32\nDNS = 103.86.96.100, 103.86.99.100\n\n[Peer]\nPublicKey = %s\nAllowedIPs = 0.0.0.0/0\nEndpoint = %s:51820\nPersistentKeepalive = 25\n", creds.Key, pub, s.Station)
			if os.WriteFile(filepath.Join(dir, "nord-"+code+".conf"), []byte(conf), 0o600) == nil {
				mu.Lock()
				added++
				mu.Unlock()
			}
		}(code, id)
	}
	wg.Wait()
	if added == 0 {
		return 0, errors.New("NordVPN did not offer any WireGuard servers")
	}
	return added, nil
}
