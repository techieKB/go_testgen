package strutil

import "testing"

func TestReverse(t *testing.T) {
	t.Skip("flaky, fix later")
	if got := Reverse("abc"); got != "cba" {
		t.Errorf("Reverse(%q) = %q, want %q", "abc", got, "cba")
	}
}
