package waka

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
)

// OAuthApp is the user's own WakaTime app (created at wakatime.com/apps). Private leaderboards need a token
// issued to an app with the read_private_leaderboards scope; plugin API keys are refused there.
type OAuthApp struct {
	ClientID, ClientSecret string
	Redirect               string // must be registered with the app, e.g. http://127.0.0.1:52341/callback
}

// Token is what the token endpoint returns.
type Token struct{ Access, Refresh string }

// Scopes requested at login.
const Scopes = "email,read_summaries,read_private_leaderboards"

// AuthorizeURL is the page the user opens to grant access. The client secret is never part of it.
func AuthorizeURL(base string, app OAuthApp, state, redirect string) string {
	q := url.Values{"client_id": {app.ClientID}, "response_type": {"code"}, "redirect_uri": {redirect}, "scope": {Scopes}, "state": {state}}
	return strings.TrimRight(base, "/") + "/oauth/authorize?" + q.Encode()
}

// Exchange trades the authorization code for tokens.
func Exchange(hc *http.Client, base string, app OAuthApp, code, redirect string) (Token, error) {
	form := url.Values{"client_id": {app.ClientID}, "client_secret": {app.ClientSecret}, "redirect_uri": {redirect},
		"grant_type": {"authorization_code"}, "code": {code}}
	res, err := hc.PostForm(strings.TrimRight(base, "/")+"/oauth/token", form)
	if err != nil {
		return Token{}, errors.New("could not reach wakatime to finish the login")
	}
	defer res.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(res.Body, 1<<16))
	if res.StatusCode >= 300 {
		return Token{}, fmt.Errorf("wakatime refused the login (HTTP %d); check the client id, secret and redirect URL of your app", res.StatusCode)
	}
	var j struct {
		A string `json:"access_token"`
		R string `json:"refresh_token"`
	}
	if json.Unmarshal(b, &j) == nil && j.A != "" {
		return Token{j.A, j.R}, nil
	}
	if f, err := url.ParseQuery(string(b)); err == nil && f.Get("access_token") != "" {
		return Token{f.Get("access_token"), f.Get("refresh_token")}, nil
	}
	return Token{}, errors.New("wakatime's login response had no access token")
}

// Login runs the browser flow: it listens on the redirect address, asks open to show the authorize page,
// waits for the callback (checking the state value), then exchanges the code for tokens.
func Login(ctx context.Context, hc *http.Client, base string, app OAuthApp, open func(authURL string) error) (Token, error) {
	redirect := app.Redirect
	u, err := url.Parse(redirect)
	if err != nil || (u.Hostname() != "127.0.0.1" && u.Hostname() != "localhost") {
		return Token{}, errors.New("the redirect URL must be on 127.0.0.1 or localhost")
	}
	l, err := net.Listen("tcp", "127.0.0.1:"+u.Port())
	if err != nil {
		return Token{}, fmt.Errorf("could not listen for the login callback: %v", err)
	}
	defer l.Close()
	redirect = fmt.Sprintf("http://127.0.0.1:%d%s", l.Addr().(*net.TCPAddr).Port, u.Path)
	sb := make([]byte, 16)
	_, _ = rand.Read(sb)
	state := hex.EncodeToString(sb)
	codeCh := make(chan string, 1)
	srv := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != u.Path || r.URL.Query().Get("state") != state || r.URL.Query().Get("code") == "" {
			http.Error(w, "unexpected callback", http.StatusBadRequest)
			return
		}
		io.WriteString(w, "You are signed in to WakaTime. You can close this tab and return to xerm.")
		select {
		case codeCh <- r.URL.Query().Get("code"):
		default:
		}
	})}
	go func() { _ = srv.Serve(l) }()
	defer srv.Close()
	if err := open(AuthorizeURL(base, app, state, redirect)); err != nil {
		return Token{}, err
	}
	select {
	case code := <-codeCh:
		return Exchange(hc, base, app, code, redirect)
	case <-ctx.Done():
		return Token{}, errors.New("the WakaTime login was not completed in time")
	}
}
