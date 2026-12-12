from pathlib import Path

import pytest

import testgen
from testgen.cli import main
from testgen.llm import MockClient, Response, StopReason, Usage

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"


def test_package_imports() -> None:
    assert testgen.__version__


def test_cli_runs_agent_on_target(capsys: pytest.CaptureFixture[str]) -> None:
    client = MockClient(replies=[Response(text="done", stop_reason=StopReason.END_TURN, usage=Usage(3, 4))])

    code = main([str(TOY), "--model", "test-model"], client=client)

    assert code == 0
    out = capsys.readouterr().out
    assert "done" in out
    assert "status: done" in out
    task = client.calls[0].messages[0].text
    assert str(TOY.resolve()) in task


def test_cli_rejects_missing_target(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["does/not/exist"], client=MockClient(replies=[]))

    assert code == 2
    assert "not a directory" in capsys.readouterr().err
