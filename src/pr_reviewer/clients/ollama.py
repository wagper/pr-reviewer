"""Thin wrapper over Ollama's local HTTP API."""

import httpx
from pydantic import ValidationError

from pr_reviewer.config import Settings
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.schema import ReviewResult


class OllamaClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def review(self, system_prompt: str, diff: str) -> ReviewResult:
        model = self.settings.model
        max_answer_tokens = self.settings.max_answer_tokens

        response = self._chat(system_prompt, diff)
        if response.status_code == 404:
            raise PRReviewerError(
                f"Model '{model}' is not installed. Run: ollama pull {model}"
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
            if body["eval_count"] < max_answer_tokens:
                raise ContextWindowExceededError("No room left for the answer.")
            raise PRReviewerError(
                f"{model} did not finish its answer within "
                f"{max_answer_tokens} tokens."
            )

        try:
            return ReviewResult.model_validate_json(body["message"]["content"])
        except ValidationError as exc:
            raise PRReviewerError(
                f"{model} returned findings in an invalid format."
            ) from exc

    def _chat(self, system_prompt: str, diff: str) -> httpx.Response:
        try:
            return httpx.post(
                f"{self.settings.ollama_url}/api/chat",
                json={
                    "model": self.settings.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": diff},
                    ],
                    "format": ReviewResult.model_json_schema(),
                    "options": {
                        "num_ctx": self.settings.context_tokens,
                        "num_predict": self.settings.max_answer_tokens,
                    },
                    # By default Ollama silently drops input that does not fit.
                    "truncate": False,
                    "stream": False,
                },
                timeout=self.settings.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise PRReviewerError(
                f"{self.settings.model} did not answer within "
                f"{self.settings.timeout_seconds:g} seconds."
            ) from exc
        except httpx.RequestError as exc:
            raise PRReviewerError(
                f"Could not reach Ollama at {self.settings.ollama_url}. "
                "Is it running?"
            ) from exc


def _is_context_overflow(error: str) -> bool:
    return "exceed" in error and "context" in error
