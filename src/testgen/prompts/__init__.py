"""Prompt files shipped with the package."""

from importlib.resources import files


def load_system_prompt() -> str:
    return files("testgen.prompts").joinpath("system.md").read_text(encoding="utf-8")


def load_reviewer_prompt() -> str:
    return files("testgen.prompts").joinpath("reviewer.md").read_text(encoding="utf-8")
