// Package maint keeps xerm's footprint small: it trims logs, prunes stale files and old backups.
// Everything here only ever touches files xerm itself wrote.
package maint

import (
	"bytes"
	"os"
	"path/filepath"
	"sort"
	"time"
)

// TrimLines keeps only the last keep lines of path when the file is larger than maxBytes.
func TrimLines(path string, maxBytes int64, keep int) error {
	fi, err := os.Stat(path)
	if err != nil || fi.Size() <= maxBytes {
		return nil
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	lines := bytes.Split(bytes.TrimRight(b, "\n"), []byte("\n"))
	if len(lines) > keep {
		lines = lines[len(lines)-keep:]
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, append(bytes.Join(lines, []byte("\n")), '\n'), fi.Mode().Perm()); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// PruneOld deletes files matching pattern that were last modified more than age ago; it returns how many.
func PruneOld(pattern string, age time.Duration) int {
	paths, _ := filepath.Glob(pattern)
	n := 0
	for _, p := range paths {
		if fi, err := os.Stat(p); err == nil && !fi.IsDir() && time.Since(fi.ModTime()) > age && os.Remove(p) == nil {
			n++
		}
	}
	return n
}

// KeepNewest deletes all but the newest keep files matching pattern; it returns how many were removed.
func KeepNewest(pattern string, keep int) int {
	paths, _ := filepath.Glob(pattern)
	type f struct {
		p string
		t time.Time
	}
	var fs []f
	for _, p := range paths {
		if fi, err := os.Stat(p); err == nil && !fi.IsDir() {
			fs = append(fs, f{p, fi.ModTime()})
		}
	}
	sort.Slice(fs, func(i, j int) bool { return fs[i].t.After(fs[j].t) })
	n := 0
	for i := keep; i < len(fs); i++ {
		if os.Remove(fs[i].p) == nil {
			n++
		}
	}
	return n
}
