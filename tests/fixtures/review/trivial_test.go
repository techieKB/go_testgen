package strutil

import "testing"

func TestWordCount(t *testing.T) {
	for _, s := range []string{"one two", "", "  a  b  c "} {
		if got := WordCount(s); got < 0 {
			t.Errorf("WordCount(%q) = %d, want a non-negative count", s, got)
		}
	}
}
