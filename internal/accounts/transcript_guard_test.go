package accounts

import "testing"

func TestCopyTranscriptRejectsOddPaths(t *testing.T) {
	d := t.TempDir()
	for _, src := range []string{"/tmp/../etc/passwd", "/tmp/proj/notes.txt", "/tmp/pro j/s.jsonl"} {
		if err := CopyTranscript(src, d); err == nil {
			t.Errorf("%q should be refused", src)
		}
	}
	if err := CopyTranscript("/tmp/proj/s.jsonl", "../escape"); err == nil {
		t.Error("a destination with .. should be refused")
	}
}
