"""Orchestrates: diff + prompt -> model client -> structured ReviewResult."""

import logging

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.prompts import SYSTEM_PROMPT
from pr_reviewer.schema import ReviewResult

logger = logging.getLogger(__name__)

# Keeps a noisy small local model from choking on huge diffs. Real sizing
# (hierarchical review per ADR-0002 §5.8) comes later.
MAX_DIFF_CHARS = 60_000


def review_diff(client: ModelClient, diff: str) -> ReviewResult:
    if len(diff) > MAX_DIFF_CHARS:
        logger.warning(
            "Diff is %d chars, truncating to %d.", len(diff), MAX_DIFF_CHARS
        )
        diff = diff[:MAX_DIFF_CHARS]
    return client.review(SYSTEM_PROMPT, diff)
