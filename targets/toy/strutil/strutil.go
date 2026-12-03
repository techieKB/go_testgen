// Package strutil holds small string helpers. It is the first target for testgen.
package strutil

import (
	"errors"
	"strings"
	"unicode"
	"unicode/utf8"
)

// ErrInvalidWidth is returned by Truncate when width is negative.
var ErrInvalidWidth = errors.New("strutil: width must not be negative")

// Reverse returns s with its runes in reverse order. Multi-byte runes stay intact.
func Reverse(s string) string {
	r := []rune(s)
	for i, j := 0, len(r)-1; i < j; i, j = i+1, j-1 {
		r[i], r[j] = r[j], r[i]
	}
	return string(r)
}

// IsPalindrome reports whether s reads the same backwards, ignoring case,
// spaces and punctuation. The empty string is a palindrome.
func IsPalindrome(s string) bool {
	var letters []rune
	for _, r := range s {
		if unicode.IsLetter(r) || unicode.IsDigit(r) {
			letters = append(letters, unicode.ToLower(r))
		}
	}
	for i, j := 0, len(letters)-1; i < j; i, j = i+1, j-1 {
		if letters[i] != letters[j] {
			return false
		}
	}
	return true
}

// Truncate shortens s to at most width runes. When it cuts, the last rune is
// replaced by "…". A width of 0 returns "". A negative width is an error.
func Truncate(s string, width int) (string, error) {
	if width < 0 {
		return "", ErrInvalidWidth
	}
	if utf8.RuneCountInString(s) <= width {
		return s, nil
	}
	if width == 0 {
		return "", nil
	}
	r := []rune(s)
	return string(r[:width-1]) + "…", nil
}

// WordCount returns how many whitespace-separated words s contains.
func WordCount(s string) int {
	return len(strings.Fields(s))
}
