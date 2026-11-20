package nettest

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func server() *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/__down":
			if r.URL.Query().Get("bytes") == "0" {
				return
			}
			chunk := []byte(strings.Repeat("x", 32<<10))
			for i := 0; i < 400; i++ {
				if _, err := w.Write(chunk); err != nil {
					return
				}
			}
		case "/__up":
			_, _ = io.Copy(io.Discard, r.Body)
		}
	}))
}

func wait(t *testing.T, tt *Tester) Result {
	for i := 0; i < 200; i++ {
		if r := tt.Status(); r.Phase == "done" {
			return r
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("test did not finish")
	return Result{}
}

func TestMeasuresLatencyDownloadAndUpload(t *testing.T) {
	s := server()
	defer s.Close()
	tt := &Tester{Base: s.URL, DownTime: 300 * time.Millisecond, UpTime: 300 * time.Millisecond}
	if r := tt.Status(); r.Phase != "idle" {
		t.Fatalf("fresh tester = %+v", r)
	}
	if !tt.Start(context.Background()) {
		t.Fatal("did not start")
	}
	if tt.Start(context.Background()) {
		t.Fatal("a second test started while one was running")
	}
	r := wait(t, tt)
	if r.Err != "" || r.PingMS <= 0 || r.DownMbps <= 0 || r.UpMbps <= 0 || r.At == 0 {
		t.Fatalf("result = %+v", r)
	}
}

func TestNoServerGivesAReadableError(t *testing.T) {
	tt := &Tester{Base: "http://127.0.0.1:1", Client: &http.Client{Timeout: time.Second}}
	tt.Start(context.Background())
	r := wait(t, tt)
	if r.Err == "" || !strings.Contains(r.Err, "no internet") {
		t.Fatalf("result = %+v", r)
	}
}
