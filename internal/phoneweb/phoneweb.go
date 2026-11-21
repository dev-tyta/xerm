// Package phoneweb is a small phone-friendly page for watching agents and answering them from away from the desk. It is off
// until you turn it on, listens only on loopback and the private Tailscale address (never on all interfaces), needs a pairing code
// shown on the computer, and asks for a confirm tap before anything is typed into an agent. Everything it does is written to an
// audit log.
package phoneweb

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"math/big"
	"net"
	"net/http"
	"os"
	"os/exec"
	"strings"
	"sync"
	"time"

	"xerm/internal/approve"
	"xerm/internal/session"
)

const (
	cookieName  = "xerm_phone"
	pairTTL     = 5 * time.Minute
	maxFails    = 5
	lockFor     = 10 * time.Minute
	confirmTTL  = 2 * time.Minute
	maxBody     = 16 << 10
	maxPromptCh = 4000
)

// Backend is what the page needs from the daemon.
type Backend interface {
	Views() []session.View
	Handle(op string, raw json.RawMessage) (any, error)
}

type device struct {
	Label   string `json:"label"`
	Created int64  `json:"created"`
}

type pending struct {
	sid, text string
	exp       time.Time
}

// Server holds the pairing state and serves the page.
type Server struct {
	B         Backend
	StatePath string // paired devices (hashes of their tokens)
	AuditPath string
	Port      int

	mu       sync.Mutex
	tokens   map[string]device // sha256(token) -> device
	code     string
	codeExp  time.Time
	fails    int
	lockTill time.Time
	pend     map[string]pending
	servers  []*http.Server
	addrs    []string // where the listeners actually are
	now      func() time.Time
}

func (s *Server) clock() time.Time {
	if s.now != nil {
		return s.now()
	}
	return time.Now()
}

func hash(token string) string {
	h := sha256.Sum256([]byte(token))
	return hex.EncodeToString(h[:])
}

func randHex(n int) string {
	b := make([]byte, n)
	rand.Read(b)
	return hex.EncodeToString(b)
}

func (s *Server) load() {
	if s.tokens != nil {
		return
	}
	s.tokens = map[string]device{}
	if b, err := os.ReadFile(s.StatePath); err == nil {
		json.Unmarshal(b, &s.tokens)
	}
}

func (s *Server) save() {
	b, _ := json.Marshal(s.tokens)
	os.WriteFile(s.StatePath, b, 0o600)
}

// NewPairCode makes a one-time 8-digit code, good for five minutes. A new code replaces the old one.
func (s *Server) NewPairCode() (string, time.Time) {
	s.mu.Lock()
	defer s.mu.Unlock()
	n, _ := rand.Int(rand.Reader, big.NewInt(100000000))
	s.code = fmt.Sprintf("%08d", n.Int64())
	s.codeExp = s.clock().Add(pairTTL)
	return s.code, s.codeExp
}

// Revoke forgets every paired phone.
func (s *Server) Revoke() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	n := len(s.tokens)
	s.tokens = map[string]device{}
	s.save()
	return n
}

// Paired is how many phones are paired.
func (s *Server) Paired() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.load()
	return len(s.tokens)
}

func (s *Server) audit(dev, action, sid, detail string) {
	if s.AuditPath == "" {
		return
	}
	f, err := os.OpenFile(s.AuditPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return
	}
	defer f.Close()
	b, _ := json.Marshal(map[string]any{"ts": s.clock().Unix(), "device": dev, "action": action, "sid": sid, "detail": detail})
	f.Write(append(b, '\n'))
}

// Handler is the whole HTTP surface.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/", s.page)
	mux.HandleFunc("/api/pair", s.guard(false, s.pair))
	mux.HandleFunc("/api/agents", s.guard(true, s.agents))
	mux.HandleFunc("/api/tasks", s.guard(true, s.tasksList))
	mux.HandleFunc("/api/note", s.guard(true, s.note))
	mux.HandleFunc("/api/thread", s.guard(true, s.thread))
	mux.HandleFunc("/api/prompt", s.guard(true, s.prompt))
	mux.HandleFunc("/api/confirm", s.guard(true, s.confirm))
	mux.HandleFunc("/api/approve", s.guard(true, s.approveReq))
	return s.hostCheck(mux)
}

// hostCheck refuses requests whose Host header is not an address or a tailnet name: a web page on the internet cannot make your
// browser talk to this server under its own name (DNS rebinding).
func (s *Server) hostCheck(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host := r.Host
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
		host = strings.Trim(host, "[]")
		if net.ParseIP(host) == nil && host != "localhost" && !strings.HasSuffix(host, ".ts.net") {
			http.Error(w, "unknown host", http.StatusMisdirectedRequest)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		next.ServeHTTP(w, r)
	})
}

type ctxKey struct{}

// guard wraps an API handler: JSON only, bounded body, a custom header on writes (a cross-site page cannot set it), and for
// protected routes a valid paired-device cookie.
func (s *Server) guard(auth bool, h func(w http.ResponseWriter, r *http.Request, dev string)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPost {
			if r.Header.Get("X-Xerm") != "1" {
				jsonErr(w, http.StatusForbidden, "missing header")
				return
			}
			r.Body = http.MaxBytesReader(w, r.Body, maxBody)
		}
		dev := ""
		if auth {
			c, err := r.Cookie(cookieName)
			if err != nil {
				jsonErr(w, http.StatusUnauthorized, "pair this phone first")
				return
			}
			s.mu.Lock()
			s.load()
			d, ok := s.tokens[hash(c.Value)]
			s.mu.Unlock()
			if !ok {
				jsonErr(w, http.StatusUnauthorized, "pair this phone first")
				return
			}
			dev = d.Label
		}
		h(w, r, dev)
	}
}

func jsonOut(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(v)
}

func jsonErr(w http.ResponseWriter, code int, msg string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(map[string]string{"error": msg})
}

func (s *Server) pair(w http.ResponseWriter, r *http.Request, _ string) {
	var in struct{ Code, Label string }
	if json.NewDecoder(r.Body).Decode(&in) != nil {
		jsonErr(w, http.StatusBadRequest, "bad request")
		return
	}
	s.mu.Lock()
	s.load()
	now := s.clock()
	if now.Before(s.lockTill) {
		s.mu.Unlock()
		jsonErr(w, http.StatusTooManyRequests, "too many wrong codes; wait ten minutes")
		return
	}
	ok := s.code != "" && now.Before(s.codeExp) && subtle.ConstantTimeCompare([]byte(strings.TrimSpace(in.Code)), []byte(s.code)) == 1
	if !ok {
		s.fails++
		if s.fails >= maxFails {
			s.lockTill, s.fails, s.code = now.Add(lockFor), 0, ""
		}
		s.mu.Unlock()
		jsonErr(w, http.StatusForbidden, "wrong or expired code")
		return
	}
	s.code, s.fails = "", 0 // a code works once
	token := randHex(32)
	label := strings.TrimSpace(in.Label)
	if label == "" || len(label) > 40 {
		label = "phone"
	}
	s.tokens[hash(token)] = device{Label: label, Created: now.Unix()}
	s.save()
	s.mu.Unlock()
	s.audit(label, "paired", "", "")
	http.SetCookie(w, &http.Cookie{Name: cookieName, Value: token, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode, MaxAge: 90 * 24 * 3600, Secure: r.Header.Get("X-Forwarded-Proto") == "https" || r.TLS != nil})
	jsonOut(w, map[string]bool{"ok": true})
}

type agentOut struct {
	SID     string      `json:"sid"`
	Project string      `json:"project"`
	Agent   string      `json:"agent"`
	Status  string      `json:"status"`
	Now     string      `json:"now"`
	Text    string      `json:"text"`
	Ask     string      `json:"ask"`
	Age     int         `json:"age"`
	Prompt  *promptInfo `json:"prompt,omitempty"`

	Branch   string         `json:"branch,omitempty"`
	Mode     string         `json:"mode,omitempty"`
	Model    string         `json:"model,omitempty"`
	Account  string         `json:"account,omitempty"`
	Context  float64        `json:"context,omitempty"`
	Cost     float64        `json:"cost,omitempty"`
	Calls    int            `json:"calls"`
	Live     bool           `json:"live"`
	Subs     int            `json:"subagents,omitempty"`
	Tasks    []session.Task `json:"tasks,omitempty"`
	Files    []string       `json:"files,omitempty"`
	Activity []int          `json:"activity,omitempty"`
	Skills   map[string]int `json:"skills,omitempty"`
	MCP      map[string]int `json:"mcp,omitempty"`
	Agents   map[string]int `json:"sub_agents,omitempty"`
	Title    string         `json:"title,omitempty"`
}

type promptInfo struct {
	Tool        string `json:"tool"`
	Command     string `json:"command"`
	Destructive bool   `json:"destructive"`
}

func clip(s string, n int) string {
	s = strings.TrimSpace(s)
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

func (s *Server) agents(w http.ResponseWriter, r *http.Request, _ string) {
	out := []agentOut{}
	for _, v := range s.B.Views() {
		a := agentOut{SID: v.SID, Project: v.Project, Agent: v.Agent, Status: string(v.Status), Text: clip(v.Text, 500), Ask: clip(v.Prompt, 200), Age: v.AgeSec}
		if v.Now != nil {
			a.Now = clip(v.Now.Summary, 200)
		}
		a.Branch, a.Mode, a.Model, a.Account, a.Title = v.Branch, v.Method.Mode, v.Method.Model, v.Account, clip(v.Title, 120)
		a.Context, a.Cost, a.Calls, a.Live, a.Subs = v.ContextPct, v.CostUSD, v.ToolCalls, v.Live, v.Subagents
		a.Tasks, a.Activity, a.Skills, a.Agents = v.Tasks, v.Activity, v.Method.Skills, v.Method.SubAgents
		if len(v.Files) > 12 {
			a.Files = v.Files[len(v.Files)-12:]
		} else {
			a.Files = v.Files
		}
		if len(v.Method.MCP) > 0 {
			a.MCP = map[string]int{}
			for srv, tools := range v.Method.MCP {
				for _, n := range tools {
					a.MCP[srv] += n
				}
			}
		}
		if v.Status == session.Waiting {
			if res, err := s.B.Handle("inspect", mustJSON(map[string]string{"sid": v.SID})); err == nil {
				if in, ok := res.(approve.Inspection); ok && in.OK {
					a.Prompt = &promptInfo{Tool: in.Prompt.Tool, Command: clip(in.Prompt.Command, 400), Destructive: in.Class == approve.Destructive}
				}
			}
		}
		out = append(out, a)
	}
	jsonOut(w, out)
}

// tasksList is the task queue, read only: starting work stays a decision made at the computer.
func (s *Server) tasksList(w http.ResponseWriter, r *http.Request, _ string) {
	res, err := s.B.Handle("task.list", nil)
	if err != nil {
		jsonErr(w, http.StatusConflict, err.Error())
		return
	}
	var t struct {
		Tasks []struct {
			ID       string `json:"id"`
			Title    string `json:"title"`
			Project  string `json:"project"`
			State    string `json:"state"`
			Schedule string `json:"schedule"`
			Progress string `json:"progress"`
		} `json:"tasks"`
	}
	b, _ := json.Marshal(res)
	json.Unmarshal(b, &t)
	out := []map[string]string{}
	for _, x := range t.Tasks {
		out = append(out, map[string]string{"id": x.ID, "title": clip(x.Title, 120), "project": strings.TrimRight(x.Project, "/")[strings.LastIndex(strings.TrimRight(x.Project, "/"), "/")+1:], "state": x.State, "schedule": x.Schedule, "progress": clip(x.Progress, 160)})
	}
	jsonOut(w, out)
}

// note saves a short note that every agent working in the chosen project (or anywhere) can read.
func (s *Server) note(w http.ResponseWriter, r *http.Request, dev string) {
	var in struct{ Text, Kind, Project string }
	if json.NewDecoder(r.Body).Decode(&in) != nil || strings.TrimSpace(in.Text) == "" || len(in.Text) > 2000 {
		jsonErr(w, http.StatusBadRequest, "write a note (up to 2000 characters)")
		return
	}
	kind := map[string]bool{"fact": true, "decision": true, "todo": true, "warning": true}[in.Kind]
	if !kind {
		in.Kind = "fact"
	}
	if _, err := s.B.Handle("memory.add", mustJSON(map[string]string{"agent": "phone", "kind": in.Kind, "project": "", "text": in.Text})); err != nil {
		jsonErr(w, http.StatusConflict, err.Error())
		return
	}
	s.audit(dev, "note", "", clip(in.Text, 200))
	jsonOut(w, map[string]bool{"ok": true})
}

// thread is the recent conversation of one agent, trimmed for a small screen.
func (s *Server) thread(w http.ResponseWriter, r *http.Request, _ string) {
	sid := r.URL.Query().Get("sid")
	res, err := s.B.Handle("convo.get", mustJSON(map[string]any{"sid": sid, "limit": 24}))
	if err != nil {
		jsonErr(w, http.StatusNotFound, err.Error())
		return
	}
	var t struct {
		Turns []struct {
			Role  string `json:"role"`
			TS    int64  `json:"ts"`
			Text  string `json:"text"`
			Tools []struct {
				Label string `json:"label"`
			} `json:"tools"`
		} `json:"turns"`
	}
	b, _ := json.Marshal(res)
	json.Unmarshal(b, &t)
	type turn struct {
		Role  string   `json:"role"`
		TS    int64    `json:"ts"`
		Text  string   `json:"text"`
		Tools []string `json:"tools,omitempty"`
	}
	out := []turn{}
	for _, x := range t.Turns {
		tt := turn{Role: x.Role, TS: x.TS, Text: clip(x.Text, 1500)}
		for _, g := range x.Tools {
			tt.Tools = append(tt.Tools, g.Label)
		}
		out = append(out, tt)
	}
	jsonOut(w, out)
}

func mustJSON(v any) json.RawMessage { b, _ := json.Marshal(v); return b }

// prompt only stages the text; nothing reaches the agent until /api/confirm.
func (s *Server) prompt(w http.ResponseWriter, r *http.Request, dev string) {
	var in struct{ SID, Text string }
	if json.NewDecoder(r.Body).Decode(&in) != nil || strings.TrimSpace(in.Text) == "" || len(in.Text) > maxPromptCh {
		jsonErr(w, http.StatusBadRequest, "write a prompt (up to 4000 characters)")
		return
	}
	id := randHex(8)
	s.mu.Lock()
	if s.pend == nil {
		s.pend = map[string]pending{}
	}
	now := s.clock()
	for k, p := range s.pend {
		if now.After(p.exp) {
			delete(s.pend, k)
		}
	}
	s.pend[id] = pending{sid: in.SID, text: in.Text, exp: now.Add(confirmTTL)}
	s.mu.Unlock()
	s.audit(dev, "prompt-staged", in.SID, clip(in.Text, 200))
	jsonOut(w, map[string]string{"id": id})
}

func (s *Server) confirm(w http.ResponseWriter, r *http.Request, dev string) {
	var in struct{ ID string }
	json.NewDecoder(r.Body).Decode(&in)
	s.mu.Lock()
	p, ok := s.pend[in.ID]
	delete(s.pend, in.ID) // one tap sends one prompt
	s.mu.Unlock()
	if !ok || s.clock().After(p.exp) {
		jsonErr(w, http.StatusGone, "that prompt expired; write it again")
		return
	}
	if _, err := s.B.Handle("send", mustJSON(map[string]string{"sid": p.sid, "text": p.text})); err != nil {
		s.audit(dev, "prompt-refused", p.sid, err.Error())
		jsonErr(w, http.StatusConflict, err.Error())
		return
	}
	s.audit(dev, "prompt-sent", p.sid, clip(p.text, 200))
	jsonOut(w, map[string]bool{"sent": true})
}

// approveReq approves one waiting prompt, never a destructive one, and only if the command still shown is the one the phone saw.
func (s *Server) approveReq(w http.ResponseWriter, r *http.Request, dev string) {
	var in struct{ SID, Expect string }
	json.NewDecoder(r.Body).Decode(&in)
	res, err := s.B.Handle("inspect", mustJSON(map[string]string{"sid": in.SID}))
	if err != nil {
		jsonErr(w, http.StatusConflict, err.Error())
		return
	}
	insp, ok := res.(approve.Inspection)
	if !ok || !insp.OK {
		jsonErr(w, http.StatusConflict, "nothing is waiting")
		return
	}
	if insp.Class == approve.Destructive {
		s.audit(dev, "approve-refused", in.SID, "destructive")
		jsonErr(w, http.StatusForbidden, "this one can delete or overwrite things: approve it at the computer")
		return
	}
	if clip(insp.Prompt.Command, 400) != strings.TrimSpace(in.Expect) {
		jsonErr(w, http.StatusConflict, "the prompt changed; look again")
		return
	}
	out, err := s.B.Handle("approve", mustJSON(map[string]string{"sid": in.SID, "expect": insp.Prompt.Command, "mode": "single"}))
	if err != nil {
		jsonErr(w, http.StatusConflict, err.Error())
		return
	}
	s.audit(dev, "approved", in.SID, clip(insp.Prompt.Command, 200))
	jsonOut(w, out)
}

// Addrs are the places to listen: loopback, and the Tailscale address when Tailscale is installed. Never all interfaces.
func Addrs(port int) []string {
	out := []string{fmt.Sprintf("127.0.0.1:%d", port)}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	if b, err := exec.CommandContext(ctx, "tailscale", "ip", "-4").Output(); err == nil {
		if ip := strings.TrimSpace(strings.Split(string(b), "\n")[0]); net.ParseIP(ip) != nil {
			out = append(out, fmt.Sprintf("%s:%d", ip, port))
		}
	}
	return out
}

// Start listens on addrs. It is safe to call again: the old listeners are closed first.
func (s *Server) Start(addrs []string) error {
	s.Stop()
	var errs []string
	for _, a := range addrs {
		ln, err := net.Listen("tcp", a)
		if err != nil {
			errs = append(errs, err.Error())
			continue
		}
		srv := &http.Server{Handler: s.Handler(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 15 * time.Second, IdleTimeout: 60 * time.Second, MaxHeaderBytes: 16 << 10}
		s.mu.Lock()
		s.servers = append(s.servers, srv)
		s.addrs = append(s.addrs, a)
		s.mu.Unlock()
		go srv.Serve(ln)
	}
	if len(errs) == len(addrs) && len(addrs) > 0 {
		return errors.New(strings.Join(errs, "; "))
	}
	return nil
}

// Stop closes the listeners.
func (s *Server) Stop() {
	s.mu.Lock()
	srvs := s.servers
	s.servers, s.addrs = nil, nil
	s.mu.Unlock()
	for _, srv := range srvs {
		srv.Close()
	}
}

// Listening is where the listeners really are (not where they would be if started now).
func (s *Server) Listening() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]string(nil), s.addrs...)
}

// Running says whether any listener is up.
func (s *Server) Running() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return len(s.servers) > 0
}
