from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Usage:
    """Token counts for one model response."""

    input_tokens: int
    output_tokens: int

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )
