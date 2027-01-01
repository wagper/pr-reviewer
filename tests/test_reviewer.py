import json

import pytest

from fakes import FakeClient, FakeSource, every_tier, make_run, new_file_diff
from pr_reviewer.budget import CHARS_PER_TOKEN
from pr_reviewer.config import Settings, load_settings
from pr_reviewer.diff import number_lines, split_by_file
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.reviewer import review
from pr_reviewer.runs import RunRecord
from pr_reviewer.schema import Review, Tier


SETTINGS = Settings(generated_paths=("uv.lock",))


def file_diff(path: str, size: int) -> str:
    return f"diff --git a/{path} b/{path}\n+{'x' * size}\n"


def reviewed(diff: str, client: FakeClient, run: RunRecord | None = None) -> Review:
    return review(
        FakeSource(diff),
        every_tier(client),
        "prompt",
        run or make_run(),
        settings=SETTINGS,
    )


DIFF = file_diff("a.py", 10) + file_diff("README.md", 5000) + file_diff("b.py", 10)


def test_reviews_every_file_when_the_diff_fits():
    client = FakeClient()

    result = reviewed(DIFF, client)

    assert client.sent == DIFF
    assert result.reviewed_files == ["a.py", "README.md", "b.py"]
    assert result.skipped_files == []


def test_leaves_out_generated_files_and_lockfiles_and_names_them():
    client = FakeClient()

    result = reviewed(file_diff("uv.lock", 50) + DIFF, client)

    assert client.sent == DIFF
    assert result.generated_files == ["uv.lock"]
    assert "uv.lock" not in result.reviewed_files


def test_reviews_a_python_and_java_diff_with_the_lists_for_both(tmp_path):
    config = tmp_path / "pr-reviewer.toml"
    config.write_text('languages = ["python", "java"]')
    code = file_diff("src/main/java/com/shop/Cart.java", 10) + file_diff("cart.py", 10)
    diff = (
        file_diff("pom.xml", 10) + file_diff("service/gradle.lockfile", 900)
        + file_diff("uv.lock", 900) + code
    )
    client = FakeClient()

    result = review(
        FakeSource(diff), every_tier(client), "prompt", make_run(),
        settings=load_settings(config, {}),
    )

    assert result.triage is not None and result.triage.tier is Tier.FULL
    assert result.triage.reasons == ["instructions and automation: pom.xml"]
    assert result.generated_files == ["service/gradle.lockfile", "uv.lock"]
    assert client.sent == file_diff("pom.xml", 10) + code


def test_a_lockfile_only_diff_is_not_sent_to_a_model():
    client, run = FakeClient(), make_run()

    result = reviewed(file_diff("uv.lock", 50), client, run)

    assert client.sent is None
    assert result.triage is not None and result.triage.tier is Tier.SKIP
    assert (result.reviewed_files, result.generated_files) == ([], ["uv.lock"])
    assert (run.model, run.model_digest) == (None, None)


def test_reports_every_file_as_skipped_when_not_even_one_line_fits():
    diff = file_diff("src/auth.py", 300) + file_diff("README.md", 200)

    result = reviewed(diff, FakeClient(max_chars=0))

    assert result.reviewed_files == []
    assert result.skipped_files == ["src/auth.py", "README.md"]
    assert result.passes == 0


def test_empty_diff_is_an_error():
    with pytest.raises(PRReviewerError, match="empty"):
        reviewed("", FakeClient())


def test_records_the_input_and_exactly_what_the_model_was_sent():
    run = make_run()

    reviewed(DIFF, FakeClient(), run)

    assert run.diff == DIFF
    assert (run.source, run.repository) == ("test.diff", "local")
    [call] = run.calls
    assert call.model_input == DIFF
    assert (call.raw_answer, call.prompt_tokens, call.answer_tokens) == (
        '{"findings": []}', 10, 5)


@pytest.mark.parametrize(("path", "tier"), [("app.py", Tier.LIGHT), ("auth.py", Tier.FULL)])
def test_reviews_with_the_model_for_the_tier(path, tier):
    clients = {Tier.LIGHT: FakeClient(model="small"), Tier.FULL: FakeClient(model="big")}
    run = make_run()

    result = review(
        FakeSource(file_diff(path, 10)), clients, "prompt", run,
        settings=SETTINGS,
    )

    assert result.triage is not None and result.triage.tier is tier
    assert [t for t, client in clients.items() if client.sent] == [tier]
    assert (run.model, run.model_digest) == (clients[tier].model, "sha256:abc")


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
        reviewed(DIFF, client, run)
    assert [call.raw_answer for call in run.calls] == [client.answer]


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

    reviewed(NUMBERED_DIFF, client)

    assert "      2 | +b\n" in client.sent


def test_separates_findings_about_lines_the_model_was_not_shown():
    client = FakeClient(answer=answer_with(KEPT, OUTSIDE))

    result = reviewed(NUMBERED_DIFF, client)

    assert [f.line_start for f in result.findings] == [2]
    assert [f.line_start for f in result.rejected_findings] == [40]


# Passes


def lines(prefix: str, count: int) -> list[str]:
    return [f"{prefix} = {n}  # {'x' * 40}" for n in range(count)]


def sent_size(diff: str) -> int:
    """How long the diff is as the model is sent it, with line numbers."""
    return sum(len(number_lines(f).text) for f in split_by_file(diff))


def with_budget(chars: int) -> Settings:
    """Settings whose passes hold about this many characters of diff."""
    answer = 100
    return Settings(
        generated_paths=("uv.lock",), max_answer_tokens=answer,
        context_tokens=answer + (chars + len("prompt")) // CHARS_PER_TOKEN,
    )


def in_passes(diff: str, client: FakeClient, chars: int, run: RunRecord | None = None):
    return review(
        FakeSource(diff), every_tier(client), "prompt", run or make_run(),
        settings=with_budget(chars),
    )


def test_a_diff_too_big_for_one_pass_is_reviewed_whole_in_several():
    diff = "".join(new_file_diff(*lines(p, 20), path=f"{p}.py") for p in "abc")
    client = FakeClient()

    result = in_passes(diff, client, chars=sent_size(diff) // 2)

    assert result.reviewed_files == ["a.py", "b.py", "c.py"]
    assert result.skipped_files == []
    assert result.passes == len(client.calls) > 1
    # Every line was sent once.
    assert "".join(client.calls).count("x" * 40) == 60


def test_a_file_too_big_for_one_pass_is_split_and_every_line_reviewed():
    diff = new_file_diff(*lines("a", 90))
    client = FakeClient()

    result = in_passes(diff, client, chars=sent_size(diff) // 3)

    assert (result.reviewed_files, result.skipped_files) == (["app.py"], [])
    assert len(client.calls) >= 3
    sent = "".join(client.calls)
    assert all(f"| +{line}\n" in sent for line in lines("a", 90))


def test_a_pass_the_model_refuses_is_split_again():
    diff = "".join(new_file_diff(*lines(p, 20), path=f"{p}.py") for p in "ab")
    run = make_run()
    client = FakeClient(max_chars=sent_size(diff) // 2 + 10)

    result = in_passes(diff, client, chars=sent_size(diff) * 2, run=run)

    assert result.reviewed_files == ["a.py", "b.py"]
    assert result.skipped_files == []
    too_large = [call.too_large for call in run.calls]
    assert too_large[0] and not any(too_large[1:])
    assert result.passes == too_large.count(False)


def test_the_passes_after_a_refused_one_are_still_reviewed():
    diff = "".join(new_file_diff(*lines(p, 20), path=f"{p}.py") for p in "abc")
    one_file = sent_size(new_file_diff(*lines("a", 20), path="a.py"))
    # Planned as two passes, [a, b] and [c], but the model takes one file at a time.
    client = FakeClient(max_chars=one_file + 10)

    result = in_passes(diff, client, chars=2 * one_file + 10)

    assert result.reviewed_files == ["a.py", "b.py", "c.py"]
    assert result.passes == 3


def test_each_pass_keeps_only_findings_about_lines_it_showed():
    diff = "".join(new_file_diff(*lines(p, 20), path=f"{p}.py") for p in "ab")
    # Every pass answers with the same finding about a.py.
    client = FakeClient(answer=answer_with({"file": "a.py", "line_start": 2, "line_end": 2}))

    result = in_passes(diff, client, chars=sent_size(diff) // 2 + 10)

    assert result.passes == 2
    assert [f.file for f in result.findings] == ["a.py"]
    assert [f.file for f in result.rejected_findings] == ["a.py"]


def test_a_line_too_long_for_any_pass_is_left_out_and_named():
    diff = new_file_diff("short = 1", "long = '" + "x" * 5000 + "'", "other = 2")
    client = FakeClient()

    result = in_passes(diff, client, chars=1000)

    assert (result.reviewed_files, result.skipped_files) == (["app.py"], ["app.py"])
    assert "short = 1" in client.sent and "other = 2" in client.sent
    assert "x" * 5000 not in "".join(client.calls)
