from testgen.prompts import load_system_prompt


def test_system_prompt_is_written() -> None:
    prompt = load_system_prompt()
    assert prompt.strip()
    assert "TODO" not in prompt
