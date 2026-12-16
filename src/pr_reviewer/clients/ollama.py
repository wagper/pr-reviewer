"""Thin wrapper over Ollama's local HTTP API."""

import httpx
from pydantic import ValidationError

from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.schema import ReviewResult

DEFAULT_BASE_URL = "http://localhost:11434"
# A full context window takes minutes to process on a laptop.
TIMEOUT_SECONDS = 600.0
# Ollama's default window is small regardless of what the model supports.
CONTEXT_TOKENS = 32_768
MAX_ANSWER_TOKENS = 4_096


class OllamaClient:
    def __init__(self, model: str, base_url: str = DEFAULT_BASE_URL) -> None:
        self.model = model
        self.base_url = base_url

    def review(self, system_prompt: str, diff: str) -> ReviewResult:
        response = self._chat(system_prompt, diff)
        if response.status_code == 404:
            raise PRReviewerError(
                f"Model '{self.model}' is not installed. "
                f"Run: ollama pull {self.model}"
            )
        if response.status_code == 400 and _is_context_overflow(response.text):
            raise ContextWindowExceededError("The diff is too large for the model.")
        if response.is_error:
            raise PRReviewerError(
                f"Ollama returned HTTP {response.status_code}: {response.text}"
            )

        body = response.json()
        if body["done_reason"] == "length":
            # Stopping short of our own answer limit means the window filled up.
            if body["eval_count"] < MAX_ANSWER_TOKENS:
                raise ContextWindowExceededError("No room left for the answer.")
            raise PRReviewerError(
                f"{self.model} did not finish its answer within "
                f"{MAX_ANSWER_TOKENS} tokens."
            )

        try:
            return ReviewResult.model_validate_json(body["message"]["content"])
        except ValidationError as exc:
            raise PRReviewerError(
                f"{self.model} returned findings in an invalid format."
            ) from exc

    def _chat(self, system_prompt: str, diff: str) -> httpx.Response:
        try:
            return httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": diff},
                    ],
                    "format": ReviewResult.model_json_schema(),
                    "options": {
                        "num_ctx": CONTEXT_TOKENS,
                        "num_predict": MAX_ANSWER_TOKENS,
                    },
                    # By default Ollama silently drops input that does not fit.
                    "truncate": False,
                    "stream": False,
                },
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException as exc:
            raise PRReviewerError(
                f"{self.model} did not answer within {TIMEOUT_SECONDS:.0f} seconds."
            ) from exc
        except httpx.RequestError as exc:
            raise PRReviewerError(
                f"Could not reach Ollama at {self.base_url}. Is it running?"
            ) from exc


def _is_context_overflow(error: str) -> bool:
    return "exceed" in error and "context" in error
