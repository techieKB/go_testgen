package strutil

import "testing"

func TestReverse(t *testing.T) {
	for _, s := range []string{"abc", "héllo", ""} {
		r := []rune(s)
		for i, j := 0, len(r)-1; i < j; i, j = i+1, j-1 {
			r[i], r[j] = r[j], r[i]
		}
		want := string(r)
		if got := Reverse(s); got != want {
			t.Errorf("Reverse(%q) = %q, want %q", s, got, want)
		}
	}
}
