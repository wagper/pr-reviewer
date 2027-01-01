from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ModelReply:
    raw_answer: str
    # False when the answer hit the answer limit and was cut off.
    complete: bool
    prompt_tokens: int | None = None
    answer_tokens: int | None = None


class ModelClient(Protocol):
    # The model this client sends reviews to.
    model: str

    def review(self, system_prompt: str, diff: str) -> ModelReply:
        """Raises ContextWindowExceededError rather than reviewing part of the diff."""
        ...

    def model_digest(self) -> str | None:
        """Identifies the exact model version, since a name can point to a new
        one later. None if the provider can't say: then no finding stays open
        unless the model raises it again."""
        ...
