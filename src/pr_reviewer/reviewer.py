"""Orchestrates: diff source + prompt -> model client -> Review.
Records each step in the run as it happens, so a failed run keeps what it got."""

from pydantic import ValidationError

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.diff import number_lines, split_by_file
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.grounding import split_grounded
from pr_reviewer.runs import RunRecord
from pr_reviewer.schema import Review, ReviewResult
from pr_reviewer.sources.base import DiffSource


def review(
    source: DiffSource, client: ModelClient, system_prompt: str, run: RunRecord
) -> Review:
    snapshot = source.fetch()
    run.source = snapshot.source
    run.head_sha = snapshot.head_sha
    run.base_sha = snapshot.base_sha
    run.diff = snapshot.diff

    files = [number_lines(f) for f in split_by_file(snapshot.diff)]
    if not files:
        raise PRReviewerError("The diff is empty, so there is nothing to review.")

    skipped: list[str] = []
    while files:
        model_input = "".join(f.text for f in files)
        try:
            reply = client.review(system_prompt, model_input)
        except ContextWindowExceededError:
            # Dropping the largest file first keeps the most files in the review.
            largest = max(files, key=lambda f: len(f.text))
            files.remove(largest)
            skipped.append(largest.path)
            continue

        run.model_input = model_input
        run.raw_answer = reply.raw_answer
        run.prompt_tokens = reply.prompt_tokens
        run.answer_tokens = reply.answer_tokens
        if not reply.complete:
            raise PRReviewerError(
                "The model's answer hit max_answer_tokens before it finished."
            )
        try:
            result = ReviewResult.model_validate_json(reply.raw_answer)
        except ValidationError as exc:
            raise PRReviewerError(
                "The model returned findings in an invalid format."
            ) from exc
        grounded, rejected = split_grounded(result.findings, files)
        return Review(
            findings=grounded,
            reviewed_files=[f.path for f in files],
            skipped_files=skipped,
            rejected_findings=rejected,
        )

    return Review(findings=[], reviewed_files=[], skipped_files=skipped)
