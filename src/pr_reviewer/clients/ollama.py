"""Thin wrapper over Ollama's local HTTP API."""

from typing import Any

import httpx

from pr_reviewer.clients.base import ModelReply
from pr_reviewer.config import Settings
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.schema import ReviewResult


class OllamaClient:
    def __init__(self, settings: Settings, model: str) -> None:
        self.settings = settings
        self.model = model

    def review(self, system_prompt: str, diff: str) -> ModelReply:
        model = self.model
        response = self._send("POST", "/api/chat", json={
            "model": model,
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
        })
        if response.status_code == 404:
            raise PRReviewerError(
                f"Model '{model}' is not installed. Run: ollama pull {model}"
            )
        if response.status_code == 400 and _is_context_overflow(response.text):
            raise ContextWindowExceededError("The diff is too large for the model.")
        _raise_for_error(response)

        body = response.json()
        answer_tokens = body.get("eval_count", 0)
        complete = body.get("done_reason") != "length"
        # Stopping short of the answer limit means the window filled up.
        if not complete and answer_tokens < self.settings.max_answer_tokens:
            raise ContextWindowExceededError("No room left for the answer.")
        return ModelReply(
            raw_answer=body["message"]["content"],
            complete=complete,
            prompt_tokens=body.get("prompt_eval_count"),
            answer_tokens=answer_tokens,
        )

    def model_digest(self) -> str | None:
        response = self._send("GET", "/api/tags")
        _raise_for_error(response)
        names = {self.model, f"{self.model}:latest"}
        for model in response.json().get("models", []):
            if model.get("name") in names:
                return model.get("digest")
        return None

    def _send(self, method: str, path: str, json: Any = None) -> httpx.Response:
        try:
            return httpx.request(
                method,
                f"{self.settings.ollama_url}{path}",
                json=json,
                timeout=self.settings.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise PRReviewerError(
                f"Ollama did not answer within {self.settings.timeout_seconds:g} seconds."
            ) from exc
        except httpx.RequestError as exc:
            raise PRReviewerError(
                f"Could not reach Ollama at {self.settings.ollama_url}. Is it running?"
            ) from exc


def _raise_for_error(response: httpx.Response) -> None:
    if response.is_error:
        raise PRReviewerError(
            f"Ollama returned HTTP {response.status_code}: {response.text}"
        )


def _is_context_overflow(error: str) -> bool:
    return "exceed" in error and "context" in error
