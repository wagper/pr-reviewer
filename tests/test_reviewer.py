import json

import pytest

from fakes import FakeClient, FakeSource, every_tier, make_run
from pr_reviewer.config import Settings, load_settings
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


HIGH_RISK_FIRST = (
    file_diff("src/auth.py", 3000) + file_diff("src/app.py", 500)
    + file_diff("README.md", 200)
)


def test_drops_low_risk_files_first_and_names_them():
    client = FakeClient(max_chars=len(file_diff("src/auth.py", 3000)))

    result = reviewed(HIGH_RISK_FIRST, client)

    # The high-risk file is the largest, and it is the one that stays.
    assert client.sent == file_diff("src/auth.py", 3000)
    assert result.reviewed_files == ["src/auth.py"]
    assert result.skipped_files == ["README.md", "src/app.py"]


def test_reports_every_file_as_skipped_when_none_fit():
    result = reviewed(HIGH_RISK_FIRST, FakeClient(max_chars=0))

    assert result.reviewed_files == []
    assert sorted(result.skipped_files) == ["README.md", "src/app.py", "src/auth.py"]


def test_empty_diff_is_an_error():
    with pytest.raises(PRReviewerError, match="empty"):
        reviewed("", FakeClient())


def test_records_the_input_and_exactly_what_the_model_was_sent():
    run = make_run()

    reviewed(DIFF, FakeClient(max_chars=500), run)

    assert run.diff == DIFF
    assert (run.source, run.repository) == ("test.diff", "local")
    assert run.model_input == file_diff("a.py", 10) + file_diff("b.py", 10)
    assert (run.raw_answer, run.prompt_tokens, run.answer_tokens) == (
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

    reviewed(NUMBERED_DIFF, client)

    assert "      2 | +b\n" in client.sent


def test_separates_findings_about_lines_the_model_was_not_shown():
    client = FakeClient(answer=answer_with(KEPT, OUTSIDE))

    result = reviewed(NUMBERED_DIFF, client)

    assert [f.line_start for f in result.findings] == [2]
    assert [f.line_start for f in result.rejected_findings] == [40]
