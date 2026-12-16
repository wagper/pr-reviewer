from typing import Protocol

from pr_reviewer.schema import ReviewResult


class ModelClient(Protocol):
    def review(self, system_prompt: str, diff: str) -> ReviewResult:
        """Raises ContextWindowExceededError rather than reviewing part of the diff."""
        ...
