import pytest

from pr_reviewer.errors import ContextWindowExceededError, PRReviewerError
from pr_reviewer.reviewer import review
from pr_reviewer.schema import ReviewResult


class FakeSource:
    def __init__(self, diff: str) -> None:
        self.diff = diff

    def fetch(self) -> str:
        return self.diff


class FakeClient:
    def __init__(self, max_chars: int) -> None:
        self.max_chars = max_chars
        self.reviewed_diff: str | None = None

    def review(self, system_prompt: str, diff: str) -> ReviewResult:
        if len(diff) > self.max_chars:
            raise ContextWindowExceededError
        self.reviewed_diff = diff
        return ReviewResult(findings=[])


def file_diff(path: str, size: int) -> str:
    return f"diff --git a/{path} b/{path}\n+{'x' * size}\n"


DIFF = file_diff("a.py", 10) + file_diff("uv.lock", 5000) + file_diff("b.py", 10)


def test_reviews_every_file_when_the_diff_fits():
    client = FakeClient(max_chars=100_000)

    result = review(FakeSource(DIFF), client)

    assert client.reviewed_diff == DIFF
    assert result.reviewed_files == ["a.py", "uv.lock", "b.py"]
    assert result.skipped_files == []


def test_skips_the_largest_file_and_names_it():
    client = FakeClient(max_chars=500)

    result = review(FakeSource(DIFF), client)

    assert client.reviewed_diff == file_diff("a.py", 10) + file_diff("b.py", 10)
    assert result.reviewed_files == ["a.py", "b.py"]
    assert result.skipped_files == ["uv.lock"]


def test_reports_every_file_as_skipped_when_none_fit():
    result = review(FakeSource(DIFF), FakeClient(max_chars=0))

    assert result.reviewed_files == []
    assert sorted(result.skipped_files) == ["a.py", "b.py", "uv.lock"]


def test_empty_diff_is_an_error():
    with pytest.raises(PRReviewerError, match="empty"):
        review(FakeSource(""), FakeClient(max_chars=100))
