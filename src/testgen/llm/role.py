from enum import StrEnum


class Role(StrEnum):
    """Who sent a message. The system prompt lives on Request, not here."""

    USER = "user"
    ASSISTANT = "assistant"
