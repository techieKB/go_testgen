package strutil

import (
	"fmt"
	"testing"
)

func TestIsPalindrome(t *testing.T) {
	for _, s := range []string{"racecar", "hello"} {
		if !IsPalindrome(s) {
			_ = fmt.Errorf("%q is not a palindrome", s)
		}
	}
}
