package waka

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

var app = OAuthApp{ClientID: "app_123", ClientSecret: "sec_456", Redirect: "http://127.0.0.1:0/callback"}

func TestAuthorizeURLHasScopeStateAndRedirect(t *testing.T) {
	u, _ := url.Parse(AuthorizeURL("https://wakatime.com", app, "st8", "http://127.0.0.1:5000/callback"))
	q := u.Query()
	if u.Path != "/oauth/authorize" || q.Get("client_id") != "app_123" || q.Get("state") != "st8" || q.Get("response_type") != "code" ||
		q.Get("redirect_uri") != "http://127.0.0.1:5000/callback" || !strings.Contains(q.Get("scope"), "read_private_leaderboards") {
		t.Fatalf("url = %s", u)
	}
	if strings.Contains(u.String(), "sec_456") {
		t.Fatal("the client secret must never be in the browser URL")
	}
}

func tokenServer(t *testing.T, body, ctype string) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		f, _ := url.ParseQuery(string(b))
		if r.URL.Path != "/oauth/token" || f.Get("code") != "the-code" || f.Get("client_secret") != "sec_456" || f.Get("grant_type") != "authorization_code" {
			http.Error(w, "bad request", 400)
			return
		}
		w.Header().Set("Content-Type", ctype)
		io.WriteString(w, body)
	}))
}

func TestExchangeParsesFormEncodedAndJSONResponses(t *testing.T) {
	for _, tc := range [][2]string{
		{"access_token=waka_tok_AAA&refresh_token=waka_ref_BBB&expires_in=31536000&token_type=bearer", "application/x-www-form-urlencoded"},
		{`{"access_token":"waka_tok_AAA","refresh_token":"waka_ref_BBB","expires_in":31536000}`, "application/json"},
	} {
		srv := tokenServer(t, tc[0], tc[1])
		tok, err := Exchange(http.DefaultClient, srv.URL, app, "the-code", "http://127.0.0.1:5000/callback")
		srv.Close()
		if err != nil || tok.Access != "waka_tok_AAA" || tok.Refresh != "waka_ref_BBB" {
			t.Fatalf("%s: tok=%+v err=%v", tc[1], tok, err)
		}
	}
}

func TestExchangeErrorsNeverEchoTheSecret(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		http.Error(w, "invalid grant "+string(b), 400)
	}))
	defer srv.Close()
	_, err := Exchange(http.DefaultClient, srv.URL, app, "wrong", "http://127.0.0.1:5000/callback")
	if err == nil || strings.Contains(err.Error(), "sec_456") {
		t.Fatalf("err = %v", err)
	}
}

func TestLoginFlowOpensBrowserReceivesCodeAndExchanges(t *testing.T) {
	srv := tokenServer(t, "access_token=waka_tok_AAA&refresh_token=waka_ref_BBB", "application/x-www-form-urlencoded")
	defer srv.Close()
	open := func(authURL string) error {
		u, _ := url.Parse(authURL)
		cb := u.Query().Get("redirect_uri") + "?code=the-code&state=" + u.Query().Get("state")
		go func() { time.Sleep(50 * time.Millisecond); http.Get(cb) }()
		return nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	tok, err := Login(ctx, http.DefaultClient, srv.URL, app, open)
	if err != nil || tok.Access != "waka_tok_AAA" {
		t.Fatalf("tok=%+v err=%v", tok, err)
	}
}

func TestLoginRejectsAWrongStateAndTimesOut(t *testing.T) {
	srv := tokenServer(t, "access_token=x", "application/x-www-form-urlencoded")
	defer srv.Close()
	open := func(authURL string) error {
		u, _ := url.Parse(authURL)
		go func() {
			time.Sleep(50 * time.Millisecond)
			http.Get(u.Query().Get("redirect_uri") + "?code=the-code&state=FORGED")
		}()
		return nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), 600*time.Millisecond)
	defer cancel()
	if _, err := Login(ctx, http.DefaultClient, srv.URL, app, open); err == nil {
		t.Fatal("a callback with the wrong state must not complete the login")
	}
}
