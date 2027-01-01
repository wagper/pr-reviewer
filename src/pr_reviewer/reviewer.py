"""Orchestrates: diff source -> triage -> prompt -> model client -> Review.
Records each step in the run as it happens, so a failed run keeps what it got."""

from collections.abc import Mapping

from pydantic import ValidationError

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.config import Settings
from pr_reviewer.diff import number_lines, split_by_file
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.grounding import split_grounded
from pr_reviewer.runs import RunRecord
from pr_reviewer.schema import FileClass, Review, ReviewResult, Tier
from pr_reviewer.sources.base import DiffSource
from pr_reviewer.triage import next_to_drop, triage


def review(
    source: DiffSource,
    clients: Mapping[Tier, ModelClient],
    system_prompt: str,
    run: RunRecord,
    *,
    settings: Settings,
) -> Review:
    """Reviews with the client for the diff's tier. `clients` needs one for
    the light and full tiers."""
    snapshot = source.fetch()
    run.source = snapshot.source
    run.repository = snapshot.repository
    run.head_sha = snapshot.head_sha
    run.base_sha = snapshot.base_sha
    run.diff = snapshot.diff

    files = [number_lines(f) for f in split_by_file(snapshot.diff)]
    if not files:
        raise PRReviewerError("The diff is empty, so there is nothing to review.")

    triaged = triage(files, settings)
    generated = [f.path for f in files if triaged.classes[f.path] is FileClass.GENERATED]
    files = [f for f in files if triaged.classes[f.path] is not FileClass.GENERATED]
    if triaged.tier is Tier.SKIP:
        return Review(
            findings=[],
            reviewed_files=[],
            skipped_files=[],
            generated_files=generated,
            triage=triaged,
        )

    client = clients[triaged.tier]
    run.model = client.model
    run.model_digest = client.model_digest()

    skipped: list[str] = []
    while files:
        model_input = "".join(f.text for f in files)
        try:
            reply = client.review(system_prompt, model_input)
        except ContextWindowExceededError:
            # Low-risk files go first, so what matters most is still reviewed.
            dropped = next_to_drop(files, triaged.classes)
            files.remove(dropped)
            skipped.append(dropped.path)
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
            generated_files=generated,
            rejected_findings=rejected,
            triage=triaged,
        )

    return Review(
        findings=[],
        reviewed_files=[],
        skipped_files=skipped,
        generated_files=generated,
        triage=triaged,
    )
