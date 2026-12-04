## What changed and why

## How it was checked
- [ ] `go vet ./... && go test -race ./...`
- [ ] `python3 -B -m unittest discover -s tests/ui`
- [ ] Browser tests (`cd electron && npm test`) if the browser changed
- [ ] Looked at it on screen (light and dark) if the UI changed

## Notes for the reviewer
