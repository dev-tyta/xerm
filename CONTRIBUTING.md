# Contributing

Thanks for looking at xerm. It is small on purpose: a Go service that never stops, a GTK window, and a Chromium browser that
share one socket. Keep changes small and finish what you touch (callers, tests, docs).

## Set up

```bash
git clone https://github.com/dev-tyta/xerm && cd xerm
go build ./cmd/xerm                         # Go 1.27, standard library only
python3 -B -m unittest discover -s tests/ui # needs python3-gi (GTK 3, VTE, GtkSource)
(cd electron && npm ci && npm test)         # needs Node 22 (node:sqlite) for the browser tests
```

## Before you open a pull request

- `go vet ./... && go test -race ./...`
- `python3 -B -m unittest discover -s tests/ui`
- For anything that draws: run `scripts/test-window.sh` (headless GTK acceptance) and look at the page in light and dark.
- New logic goes in a `*_logic.py` / plain module with a unit test; GTK code stays thin.
- Interface changes follow `docs/REDESIGN.md` (labels on every control, 13 px text or more, 4.5:1 contrast, keyboard reachable).

## Rules that are not negotiable

- The daemon never stops and never blocks on the window. Closing the window must not touch agents.
- An agent never uses the browser, approves a dangerous prompt, or starts a task without the user's explicit permission.
  No environment variable, flag or setting may skip that prompt outside `XERM_TEST_MODE=1` tests.
- No telemetry, no calls to outside services without the user asking.
- Memory is a feature: the idle daemon stays under 20 MB and the window under 100 MB.

## Commit style

Short imperative subject, a body that says why. One logical change per commit.
