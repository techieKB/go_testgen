package strutil

import "testing"

func assertCount(t *testing.T, s string, want int) {
	t.Helper()
	if got := WordCount(s); got != want {
		t.Errorf("WordCount(%q) = %d, want %d", s, got, want)
	}
}

func TestWordCount(t *testing.T) {
	assertCount(t, "", 0)
	assertCount(t, "one", 1)
	assertCount(t, "  two   words ", 2)
	assertCount(t, "tab\tand\nnewline", 3)
}

func TestIsPalindrome(t *testing.T) {
	t.Run("ignores case and punctuation", func(t *testing.T) {
		if !IsPalindrome("A man, a plan, a canal: Panama") {
			t.Error("IsPalindrome(Panama sentence) = false, want true")
		}
	})
	t.Run("rejects non-palindrome", func(t *testing.T) {
		if IsPalindrome("hello") {
			t.Error(`IsPalindrome("hello") = true, want false`)
		}
	})
}
