import json

import pytest

from fakes import FakeClient, FakeSource, make_run
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.reviewer import review


def file_diff(path: str, size: int) -> str:
    return f"diff --git a/{path} b/{path}\n+{'x' * size}\n"


DIFF = file_diff("a.py", 10) + file_diff("uv.lock", 5000) + file_diff("b.py", 10)


def test_reviews_every_file_when_the_diff_fits():
    client = FakeClient()

    result = review(FakeSource(DIFF), client, "prompt", make_run())

    assert client.sent == DIFF
    assert result.reviewed_files == ["a.py", "uv.lock", "b.py"]
    assert result.skipped_files == []


def test_skips_the_largest_file_and_names_it():
    client = FakeClient(max_chars=500)

    result = review(FakeSource(DIFF), client, "prompt", make_run())

    assert client.sent == file_diff("a.py", 10) + file_diff("b.py", 10)
    assert result.reviewed_files == ["a.py", "b.py"]
    assert result.skipped_files == ["uv.lock"]


def test_reports_every_file_as_skipped_when_none_fit():
    result = review(FakeSource(DIFF), FakeClient(max_chars=0), "prompt", make_run())

    assert result.reviewed_files == []
    assert sorted(result.skipped_files) == ["a.py", "b.py", "uv.lock"]


def test_empty_diff_is_an_error():
    with pytest.raises(PRReviewerError, match="empty"):
        review(FakeSource(""), FakeClient(), "prompt", make_run())


def test_records_the_input_and_exactly_what_the_model_was_sent():
    run = make_run()

    review(FakeSource(DIFF), FakeClient(max_chars=500), "prompt", run)

    assert run.diff == DIFF
    assert run.source == "test.diff"
    assert run.model_input == file_diff("a.py", 10) + file_diff("b.py", 10)
    assert (run.raw_answer, run.prompt_tokens, run.answer_tokens) == (
        '{"findings": []}', 10, 5)


@pytest.mark.parametrize(
    ("client", "message"),
    [
        (FakeClient(answer="not json"), "invalid format"),
        (FakeClient(answer='{"findings": [', complete=False), "max_answer_tokens"),
    ],
)
def test_bad_answers_fail_but_keep_the_raw_answer(client, message):
    run = make_run()

    with pytest.raises(PRReviewerError, match=message):
        review(FakeSource(DIFF), client, "prompt", run)
    assert run.raw_answer == client.answer


NUMBERED_DIFF = "diff --git a/x.py b/x.py\n@@ -1 +1,2 @@\n a\n+b\n"
KEPT = {"file": "x.py", "line_start": 2, "line_end": 2}
OUTSIDE = {"file": "x.py", "line_start": 40, "line_end": 40}


def answer_with(*locations: dict) -> str:
    findings = [
        loc | {"category": "correctness", "severity": "high", "confidence": 0.9,
               "evidence": "e"}
        for loc in locations
    ]
    return json.dumps({"findings": findings})


def test_sends_the_model_numbered_lines():
    client = FakeClient()

    review(FakeSource(NUMBERED_DIFF), client, "prompt", make_run())

    assert "      2 | +b\n" in client.sent


def test_separates_findings_about_lines_the_model_was_not_shown():
    run = make_run()
    client = FakeClient(answer=answer_with(KEPT, OUTSIDE))

    result = review(FakeSource(NUMBERED_DIFF), client, "prompt", run)

    assert [f.line_start for f in result.findings] == [2]
    assert [f.line_start for f in result.rejected_findings] == [40]
