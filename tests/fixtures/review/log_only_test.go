package strutil

import "testing"

func TestReverse(t *testing.T) {
	for _, s := range []string{"", "abc", "héllo"} {
		got := Reverse(s)
		t.Logf("Reverse(%q) = %q", s, got)
	}
}
