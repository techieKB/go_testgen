from pathlib import Path

import pytest

import testgen
from testgen.cli import main
from testgen.llm import MockClient, Response, StopReason, ToolCall, Usage

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"


def test_package_imports() -> None:
    assert testgen.__version__


def test_cli_runs_agent_on_target(capsys: pytest.CaptureFixture[str]) -> None:
    client = MockClient(replies=[Response(text="done", stop_reason=StopReason.END_TURN, usage=Usage(3, 4))])

    code = main([str(TOY), "--model", "test-model", "--sandbox", "local", "--review", "off"], client=client)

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


def test_cli_refuses_docker_sandbox_when_docker_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("testgen.cli.docker_problem", lambda image: "the Docker daemon is not running")

    code = main([str(TOY)], client=MockClient(replies=[]))

    assert code == 2
    err = capsys.readouterr().err
    assert "Docker daemon is not running" in err
    assert "--sandbox local" in err


def test_cli_refuses_cost_budget_for_unpriced_model(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [str(TOY), "--model", "no-such-model", "--sandbox", "local", "--cost-budget", "1", "--review", "off"],
        client=MockClient(replies=[]),
    )

    assert code == 2
    assert "no price" in capsys.readouterr().err


def test_cli_reports_budget_stop(capsys: pytest.CaptureFixture[str]) -> None:
    call = ToolCall(id="c1", name="list_files", args={})
    client = MockClient(
        replies=[Response(tool_calls=[call], stop_reason=StopReason.TOOL_USE, usage=Usage(600, 600))]
    )

    code = main([str(TOY), "--sandbox", "local", "--token-budget", "1000", "--review", "off"], client=client)

    assert code == 1
    out = capsys.readouterr().out
    assert "status: budget" in out
    assert "token" in out
