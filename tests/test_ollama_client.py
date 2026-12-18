import json

import httpx
import pytest

from pr_reviewer.clients.ollama import OllamaClient
from pr_reviewer.config import Settings
from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError

SETTINGS = Settings(model="m", context_tokens=8000, max_answer_tokens=1000)


def answer(content: str = '{"findings": []}', **overrides) -> httpx.Response:
    body = {"message": {"content": content}, "done_reason": "stop", "eval_count": 5}
    return httpx.Response(200, json=body | overrides)


@pytest.fixture
def ollama(monkeypatch):
    """Returns a function that reviews a diff against a canned response."""
    sent: dict = {}

    def run(reply: httpx.Response | Exception):
        def post(url, json, timeout):
            sent.update(json)
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(httpx, "post", post)
        return OllamaClient(SETTINGS).review("prompt", "diff")

    run.sent = sent
    return run


def test_returns_findings_and_forbids_silent_truncation(ollama):
    assert ollama(answer()).findings == []
    assert ollama.sent["truncate"] is False


def test_sends_the_configured_limits(ollama):
    ollama(answer())

    assert ollama.sent["model"] == "m"
    assert ollama.sent["options"] == {"num_ctx": 8000, "num_predict": 1000}


def test_oversized_diff_exceeds_the_window(ollama):
    # Recorded from Ollama 0.35.0.
    error = json.dumps({"error": {
        "code": 400,
        "message": "request (3654 tokens) exceeds the available context size "
                   "(2048 tokens), try increasing it",
        "type": "exceed_context_size_error",
    }})

    with pytest.raises(ContextWindowExceededError):
        ollama(httpx.Response(400, json={"error": error}))


def test_window_filling_up_during_the_answer_exceeds_the_window(ollama):
    with pytest.raises(ContextWindowExceededError):
        ollama(answer('{"findings": [', done_reason="length", eval_count=137))


def test_answer_hitting_our_own_limit_is_not_a_window_problem(ollama):
    with pytest.raises(PRReviewerError, match="did not finish") as exc:
        ollama(answer("{", done_reason="length", eval_count=1000))
    assert not isinstance(exc.value, ContextWindowExceededError)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(404, json={"error": "model 'm' not found"}), "ollama pull m"),
        (httpx.Response(500, text="boom"), "HTTP 500: boom"),
        (httpx.ConnectError("refused"), "Is it running"),
        (httpx.ReadTimeout("slow"), "did not answer"),
        (answer("not json"), "invalid format"),
    ],
)
def test_failures_have_clear_messages(ollama, reply, message):
    with pytest.raises(PRReviewerError, match=message):
        ollama(reply)
