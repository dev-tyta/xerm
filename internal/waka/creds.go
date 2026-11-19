package waka

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
)

// Creds are the WakaTime secrets xerm can use. They live in a 0600 file; the API key may also come
// from ~/.wakatime.cfg. Secrets are never returned over IPC.
type Creds struct {
	APIKey string `json:"api_key,omitempty"`
	Token  string `json:"token,omitempty"` // OAuth access token (scope read_private_leaderboards)
}

var secretOK = regexp.MustCompile(`^[A-Za-z0-9._~+/=:-]{1,250}$`)

// LoadCreds reads path, filling a missing API key from the WakaTime config file.
func LoadCreds(path, cfgPath string) Creds {
	var c Creds
	if b, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(b, &c)
	}
	if c.APIKey == "" {
		c.APIKey, _ = ReadKey(cfgPath)
	}
	return c
}

// SaveCreds validates and writes c atomically with mode 0600.
func SaveCreds(path string, c Creds) error {
	for _, s := range []string{c.APIKey, c.Token} {
		if s != "" && !secretOK.MatchString(s) {
			return errors.New("that does not look like a WakaTime key or token (letters, digits and . _ ~ + / = : - only)")
		}
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	b, _ := json.Marshal(c)
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// ErrNeedsToken means leaderboards were asked for without an OAuth token.
var ErrNeedsToken = errors.New("leaderboards need a WakaTime OAuth token")

// Board is a private leaderboard.
type Board struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

// Row is one leaderboard entry.
type Row struct {
	Rank     int    `json:"rank"`
	Name     string `json:"name"`
	Seconds  int    `json:"seconds"`
	DailyAvg int    `json:"daily_avg"`
}

var boardID = regexp.MustCompile(`^[A-Za-z0-9-]{1,64}$`)

// Leaderboards lists the user's private leaderboards.
func (c *Client) Leaderboards() ([]Board, error) {
	if c.Token == "" {
		return nil, ErrNeedsToken
	}
	b, err := c.req("GET", "/users/current/leaderboards", nil, true)
	if err != nil {
		return nil, err
	}
	var raw struct {
		Data []struct {
			ID   string `json:"id"`
			Name string `json:"name"`
		} `json:"data"`
	}
	if json.Unmarshal(b, &raw) != nil {
		return nil, errors.New("unexpected wakatime response")
	}
	out := []Board{}
	for _, d := range raw.Data {
		out = append(out, Board{d.ID, d.Name})
	}
	return out, nil
}

// Leaderboard returns the ranked rows of one private leaderboard.
func (c *Client) Leaderboard(id string) ([]Row, error) {
	if c.Token == "" {
		return nil, ErrNeedsToken
	}
	if !boardID.MatchString(id) {
		return nil, errors.New("invalid leaderboard id")
	}
	b, err := c.req("GET", "/users/current/leaderboards/"+id, nil, true)
	if err != nil {
		return nil, err
	}
	var raw struct {
		Data []struct {
			Rank  int `json:"rank"`
			Total struct {
				Seconds float64 `json:"total_seconds"`
				Daily   float64 `json:"daily_average"`
			} `json:"running_total"`
			User struct {
				Display  string `json:"display_name"`
				Username string `json:"username"`
				Full     string `json:"full_name"`
			} `json:"user"`
		} `json:"data"`
	}
	if json.Unmarshal(b, &raw) != nil {
		return nil, errors.New("unexpected wakatime response")
	}
	out := []Row{}
	for _, d := range raw.Data {
		name := d.User.Display
		if name == "" {
			name = d.User.Full
		}
		if name == "" {
			name = d.User.Username
		}
		out = append(out, Row{d.Rank, name, int(d.Total.Seconds), int(d.Total.Daily)})
	}
	return out, nil
}
