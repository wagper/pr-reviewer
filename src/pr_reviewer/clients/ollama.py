"""Thin wrapper over Ollama's local HTTP API."""

import httpx

from pr_reviewer.schema import ReviewResult

DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_TIMEOUT = 120.0
# Ollama's runtime context window defaults to a small value regardless of
# what the model supports; set it explicitly or long diffs get silently
# truncated mid-generation.
DEFAULT_NUM_CTX = 16384


class OllamaClient:
    def __init__(self, model: str, base_url: str = DEFAULT_BASE_URL) -> None:
        self.model = model
        self.base_url = base_url

    def review(self, system_prompt: str, diff: str) -> ReviewResult:
        response = httpx.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": diff},
                ],
                "format": ReviewResult.model_json_schema(),
                "options": {"num_ctx": DEFAULT_NUM_CTX},
                "stream": False,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        response.raise_for_status()
        content = response.json()["message"]["content"]
        return ReviewResult.model_validate_json(content)
