package strutil

import "testing"

func TestTruncate(t *testing.T) {
	tests := []struct {
		s     string
		width int
	}{{"hello", 3}, {"hi", 5}, {"", 0}}
	for _, tt := range tests {
		got, err := Truncate(tt.s, tt.width)
		if err != nil {
			t.Fatalf("Truncate(%q, %d) error = %v", tt.s, tt.width, err)
		}
		_ = got
	}
}
