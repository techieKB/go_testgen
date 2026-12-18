package strutil

import (
	"errors"
	"testing"
)

func TestTruncate(t *testing.T) {
	t.Parallel()

	tests := []struct {
		name    string
		s       string
		width   int
		want    string
		wantErr error
	}{
		{name: "shorter than width is unchanged", s: "hi", width: 5, want: "hi"},
		{name: "exactly width is unchanged", s: "hello", width: 5, want: "hello"},
		{name: "cut replaces last rune with ellipsis", s: "hello", width: 3, want: "he…"},
		{name: "width one keeps only ellipsis", s: "hello", width: 1, want: "…"},
		{name: "width zero gives empty string", s: "hello", width: 0, want: ""},
		{name: "multi-byte runes are counted as runes", s: "héllo", width: 2, want: "h…"},
		{name: "negative width is an error", s: "hello", width: -1, wantErr: ErrInvalidWidth},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel()

			got, err := Truncate(tt.s, tt.width)
			if !errors.Is(err, tt.wantErr) {
				t.Fatalf("Truncate(%q, %d) error = %v, want %v", tt.s, tt.width, err, tt.wantErr)
			}
			if got != tt.want {
				t.Errorf("Truncate(%q, %d) = %q, want %q", tt.s, tt.width, got, tt.want)
			}
		})
	}
}
