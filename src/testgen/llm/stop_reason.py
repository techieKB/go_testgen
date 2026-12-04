from enum import StrEnum


class StopReason(StrEnum):
    """Why the model stopped. Adapters map provider values onto these."""

    END_TURN = "end_turn"
    TOOL_USE = "tool_use"
    MAX_TOKENS = "max_tokens"
    STOP_SEQUENCE = "stop_sequence"
    REFUSAL = "refusal"
    OTHER = "other"
