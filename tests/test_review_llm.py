"""Stage 2 and the two-stage combination, with scripted model replies."""

import json
import os
import shutil
from pathlib import Path
from typing import cast

import pytest

from testgen.llm import LLMError, MockClient, Response, Role, StopReason, Usage
from testgen.prompts import load_reviewer_prompt
from testgen.review import (
    VERDICT_SCHEMA,
    Finding,
    Issue,
    LLMReviewer,
    ReviewError,
    StaticReviewer,
    TwoStageReviewer,
    Verdict,
)

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"
FIXTURES = Path(__file__).parent / "fixtures" / "review"


def reply(text: str, tokens: int = 5) -> Response:
    return Response(text=text, stop_reason=StopReason.END_TURN, usage=Usage(tokens, tokens))


REJECT = json.dumps(
    {"verdict": "reject", "issues": [{"test": "TestReverse", "problem": "re-implements Reverse"}]}
)
ACCEPT = json.dumps({"verdict": "accept", "issues": []})


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    dest = tmp_path / "strutil"
    dest.mkdir()
    for name in ("strutil.go", "go.mod"):
        shutil.copy(TOY / name, dest / name)
    shutil.copy(FIXTURES / "reimplemented_test.go", dest / "strutil_test.go")
    return dest


async def test_request_asks_for_json_verdict_with_source_and_tests(pkg: Path) -> None:
    client = MockClient(replies=[reply(ACCEPT)])

    await LLMReviewer(client, "review-model", pkg).check()

    [req] = client.calls
    assert req.model == "review-model"
    assert req.system == load_reviewer_prompt()
    assert req.response_format == VERDICT_SCHEMA
    assert req.tools == []
    text = req.messages[0].text
    assert "### strutil.go" in text
    assert "### strutil_test.go" in text
    assert "func Reverse(s string) string" in text
    assert text.index("## Source files") < text.index("## Test files")


async def test_parses_rejection(pkg: Path) -> None:
    verdict, usage = await LLMReviewer(MockClient(replies=[reply(REJECT)]), "m", pkg).check()

    assert verdict == Verdict(
        verdict="reject", issues=[Issue(test="TestReverse", problem="re-implements Reverse")]
    )
    assert usage == Usage(5, 5)


async def test_retries_once_on_invalid_reply(pkg: Path) -> None:
    client = MockClient(replies=[reply("looks fine to me"), reply(ACCEPT)])

    verdict, usage = await LLMReviewer(client, "m", pkg).check()

    assert verdict.verdict == "accept"
    assert usage == Usage(10, 10)
    retry = client.calls[1].messages
    assert [m.role for m in retry] == [Role.USER, Role.ASSISTANT, Role.USER]
    assert "not valid" in retry[2].text


async def test_gives_up_after_second_invalid_reply(pkg: Path) -> None:
    client = MockClient(replies=[reply("nope"), reply('{"verdict": "maybe"}')])
    with pytest.raises(ReviewError):
        await LLMReviewer(client, "m", pkg).check()


def test_schema_and_model_agree() -> None:
    sample = {"verdict": "reject", "issues": [{"test": "TestX", "problem": "p"}]}
    assert set(VERDICT_SCHEMA["required"]) == set(sample)  # type: ignore[arg-type]
    assert Verdict.model_validate(sample).issues[0].test == "TestX"


class FakeStatic:
    def __init__(self, findings: list[Finding]) -> None:
        self.findings = findings

    async def check(self) -> list[Finding]:
        return self.findings


class FakeLLM:
    def __init__(self, outcome: Verdict | Exception) -> None:
        self.outcome = outcome
        self.calls = 0

    async def check(self) -> tuple[Verdict, Usage]:
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome, Usage(7, 3)


def two_stage(findings: list[Finding], llm: FakeLLM | None) -> TwoStageReviewer:
    return TwoStageReviewer(cast(StaticReviewer, FakeStatic(findings)), cast(LLMReviewer, llm))


SKIP = Finding("x_test.go", 6, "TestReverse", "skip", "calls t.Skip; tests must not be skipped")


async def test_static_findings_reject_without_asking_the_model() -> None:
    llm = FakeLLM(Verdict(verdict="accept"))

    result = await two_stage([SKIP], llm).review()

    assert not result.accepted
    assert result.stage == "static"
    assert "x_test.go:6 TestReverse: calls t.Skip" in result.feedback
    assert llm.calls == 0


async def test_model_rejection_becomes_feedback() -> None:
    verdict = Verdict(verdict="reject", issues=[Issue(test="TestWordCount", problem="check can never fail")])

    result = await two_stage([], FakeLLM(verdict)).review()

    assert not result.accepted
    assert result.stage == "llm"
    assert result.feedback == "- TestWordCount: check can never fail"
    assert result.usage == Usage(7, 3)


async def test_model_acceptance() -> None:
    result = await two_stage([], FakeLLM(Verdict(verdict="accept"))).review()
    assert result.accepted
    assert result.usage == Usage(7, 3)


async def test_static_only_accepts_when_static_passes() -> None:
    assert (await two_stage([], None).review()).accepted


@pytest.mark.parametrize(
    "error", [LLMError("ollama: busy", retryable=True), ReviewError("reply is not a valid verdict")]
)
async def test_model_failure_accepts_with_note(error: Exception) -> None:
    result = await two_stage([], FakeLLM(error)).review()
    assert result.accepted
    assert "model review skipped" in result.note


LIVE_MODEL = os.environ.get("TESTGEN_OLLAMA_MODEL")


@pytest.mark.skipif(not LIVE_MODEL, reason="set TESTGEN_OLLAMA_MODEL and run `ollama serve` to enable")
@pytest.mark.parametrize(
    ("fixture", "verdict"),
    [("reimplemented_test.go", "reject"), ("trivial_test.go", "reject"), ("good_table_test.go", "accept")],
)
async def test_live_model_review(pkg: Path, fixture: str, verdict: str) -> None:
    from testgen.llm.ollama_client import OllamaClient

    shutil.copy(FIXTURES / fixture, pkg / "strutil_test.go")
    result, _ = await LLMReviewer(OllamaClient(), cast(str, LIVE_MODEL), pkg).check()
    assert result.verdict == verdict, result.issues
