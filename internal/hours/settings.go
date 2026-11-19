package hours

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// DefaultSettings is Monday to Friday, 09:00 to 18:00.
func DefaultSettings() Settings {
	return Settings{StartHour: 9, EndHour: 18, Days: []int{1, 2, 3, 4, 5}}
}

// LoadSettings reads path; a missing or invalid file gives the defaults.
func LoadSettings(path string) Settings {
	s := DefaultSettings()
	b, err := os.ReadFile(path)
	if err != nil || json.Unmarshal(b, &s) != nil || s.Validate() != nil {
		return DefaultSettings()
	}
	return s
}

// Validate rejects impossible hours.
func (s Settings) Validate() error {
	if s.StartHour < 0 || s.StartHour > 23 || s.EndHour < 1 || s.EndHour > 24 || s.StartHour >= s.EndHour {
		return errors.New("working hours must satisfy 0 <= start < end <= 24")
	}
	for _, d := range s.Days {
		if d < 0 || d > 6 {
			return errors.New("days must be 0 (Sunday) to 6")
		}
	}
	if s.TZ != "" {
		if _, err := time.LoadLocation(s.TZ); err != nil {
			return errors.New("unknown time zone")
		}
	}
	return nil
}

// Location returns the configured zone (local when unset).
func (s Settings) Location() *time.Location {
	if l, err := time.LoadLocation(s.TZ); err == nil && s.TZ != "" {
		return l
	}
	return time.Local
}

// SaveSettings validates and writes s atomically.
func SaveSettings(path string, s Settings) error {
	if err := s.Validate(); err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(s, "", "  ")
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// XPrintIdle asks xprintidle for the X11 idle time. ok is false when it is not installed or fails.
func XPrintIdle() (time.Duration, bool) {
	out, err := exec.Command("xprintidle").Output()
	if err != nil {
		return 0, false
	}
	ms, err := strconv.Atoi(strings.TrimSpace(string(out)))
	if err != nil {
		return 0, false
	}
	return time.Duration(ms) * time.Millisecond, true
}
