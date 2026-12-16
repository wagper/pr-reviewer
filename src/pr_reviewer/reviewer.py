"""Orchestrates: diff source + prompt -> model client -> Review."""

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.diff import split_by_file
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.prompts import SYSTEM_PROMPT
from pr_reviewer.schema import Review
from pr_reviewer.sources.base import DiffSource


def review(source: DiffSource, client: ModelClient) -> Review:
    files = split_by_file(source.fetch())
    if not files:
        raise PRReviewerError("The diff is empty, so there is nothing to review.")

    skipped: list[str] = []
    while files:
        try:
            result = client.review(SYSTEM_PROMPT, "".join(f.text for f in files))
        except ContextWindowExceededError:
            # Dropping the largest file first keeps the most files in the review.
            largest = max(files, key=lambda f: len(f.text))
            files.remove(largest)
            skipped.append(largest.path)
        else:
            return Review(
                findings=result.findings,
                reviewed_files=[f.path for f in files],
                skipped_files=skipped,
            )

    return Review(findings=[], reviewed_files=[], skipped_files=skipped)
