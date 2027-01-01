"""Orchestrates: diff source -> triage -> passes -> model client -> Review.
Records each step in the run as it happens, so a failed run keeps what it got."""

from collections.abc import Mapping

from pydantic import ValidationError

from pr_reviewer.budget import input_budget, plan_passes
from pr_reviewer.clients.base import ModelClient
from pr_reviewer.config import Settings
from pr_reviewer.diff import number_lines, split_by_file
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.grounding import split_grounded
from pr_reviewer.runs import ModelCall, RunRecord
from pr_reviewer.schema import FileClass, Finding, Review, ReviewResult, Tier
from pr_reviewer.sources.base import DiffSource
from pr_reviewer.triage import triage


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
            passes=0,
        )

    client = clients[triaged.tier]
    run.model = client.model
    run.model_digest = client.model_digest()

    plan = plan_passes(files, input_budget(settings, system_prompt))
    queue, skipped = plan.passes, list(plan.skipped)
    findings: list[Finding] = []
    rejected: list[Finding] = []
    reviewed: list[str] = []
    passes = 0
    while queue:
        parts = queue.pop(0)
        model_input = "".join(part.text for part in parts)
        try:
            reply = client.review(system_prompt, model_input)
        except ContextWindowExceededError:
            run.calls.append(ModelCall(model_input=model_input, too_large=True))
            # The estimate was too generous for this model, so what's left is
            # planned again at half the size.
            rest = [part for later in queue for part in later]
            replanned = plan_passes(parts + rest, len(model_input) // 2)
            queue = replanned.passes
            skipped += replanned.skipped
            continue

        run.calls.append(ModelCall(
            model_input=model_input,
            raw_answer=reply.raw_answer,
            prompt_tokens=reply.prompt_tokens,
            answer_tokens=reply.answer_tokens,
        ))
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
        # Each pass is held to what it showed the model.
        grounded, outside = split_grounded(result.findings, parts)
        findings += grounded
        rejected += outside
        reviewed += [part.path for part in parts]
        passes += 1

    return Review(
        findings=findings,
        reviewed_files=_once(reviewed),
        skipped_files=_once(skipped),
        generated_files=generated,
        rejected_findings=rejected,
        triage=triaged,
        passes=passes,
    )


def _once(paths: list[str]) -> list[str]:
    return list(dict.fromkeys(paths))
