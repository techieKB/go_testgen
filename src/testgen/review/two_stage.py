from testgen.llm import LLMError
from testgen.review.llm import LLMReviewer
from testgen.review.result import ReviewError, ReviewResult
from testgen.review.static import StaticReviewer


class TwoStageReviewer:
    """Static checks first; the model is asked only when they pass, so obvious problems cost nothing.

    The static stage is required: if it cannot run, ReviewError propagates. The model stage is
    best effort: if it fails, the tests are accepted on the static result and a note says so.
    """

    def __init__(self, static: StaticReviewer, llm: LLMReviewer | None = None) -> None:
        self.static = static
        self.llm = llm

    async def review(self) -> ReviewResult:
        findings = await self.static.check()
        if findings:
            return ReviewResult(
                accepted=False, stage="static", feedback="\n".join(f.describe() for f in findings)
            )
        if self.llm is None:
            return ReviewResult(accepted=True)

        try:
            verdict, usage = await self.llm.check()
        except (LLMError, ReviewError) as e:
            return ReviewResult(accepted=True, note=f"model review skipped, static review passed: {e}")
        if verdict.verdict == "accept":
            return ReviewResult(accepted=True, usage=usage)
        issues = verdict.issues or []
        feedback = "\n".join(f"- {i.test}: {i.problem}" for i in issues) or "- the reviewer gave no details"
        return ReviewResult(accepted=False, stage="llm", feedback=feedback, usage=usage)
