import json
import subprocess
import sys

import pytest

from fakes import FakeClient, FakeSource, every_tier, make_run
from pr_reviewer.cli import _recorded_review
from pr_reviewer.config import Settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.runs import load_run, save_run, settings_hash
from pr_reviewer.sources.recorded import RecordedRunSource

SETTINGS = {"model": "some-model", "timeout_seconds": 600.0, "context_tokens": 32768}
DIFF = "diff --git a/x.py b/x.py\n+x\n"


class TestSettingsHash:
    def test_is_a_sha256_hex_digest(self):
        digest = settings_hash(SETTINGS)

        assert len(digest) == 64
        assert set(digest) <= set("0123456789abcdef")

    def test_does_not_depend_on_order(self):
        reordered = dict(reversed(list(SETTINGS.items())))

        assert settings_hash(reordered) == settings_hash(SETTINGS)

    def test_does_not_depend_on_order_inside_nested_settings(self):
        assert settings_hash({"tiers": {"a": 1, "b": 2}}) == settings_hash(
            {"tiers": {"b": 2, "a": 1}}
        )

    @pytest.mark.parametrize(
        "changed",
        [
            {**SETTINGS, "model": "other"},
            {**SETTINGS, "context_tokens": "32768"},
            {k: v for k, v in SETTINGS.items() if k != "model"},
        ],
    )
    def test_changes_when_the_settings_change(self, changed):
        assert settings_hash(changed) != settings_hash(SETTINGS)

    def test_is_the_same_in_every_python_process(self):
        # Saved runs are compared across days, so the hash must not change
        # between processes.
        code = (
            "from pr_reviewer.runs import settings_hash; "
            f"print(settings_hash({SETTINGS!r}))"
        )
        other_process = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        ).stdout.strip()

        assert other_process == settings_hash(SETTINGS)


def test_saved_run_loads_back_unchanged(tmp_path):
    run = make_run()
    run.diff = DIFF

    path = save_run(run, tmp_path / "runs")

    assert load_run(path) == run
    assert (tmp_path / "runs" / ".gitignore").read_text() == "*\n"


def test_failed_run_is_still_saved_with_its_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run = make_run()

    with pytest.raises(PRReviewerError):
        _recorded_review(
            FakeSource(DIFF),
            every_tier(FakeClient(answer="bad")),
            Settings(),
            run,
            None,
        )

    [saved] = (tmp_path / "runs").glob("*.json")
    record = load_run(saved)
    assert "invalid format" in record.error
    assert [call.raw_answer for call in record.calls] == ["bad"]
    assert record.model_digest == "sha256:abc"
    assert record.duration_seconds is not None


def test_rerun_uses_the_saved_diff(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = make_run()
    _recorded_review(
        FakeSource(DIFF, source="pr-url"),
        every_tier(FakeClient()),
        Settings(),
        first,
        None,
    )

    second = make_run()
    client = FakeClient()
    _recorded_review(
        RecordedRunSource(first), every_tier(client), Settings(), second, first
    )

    assert client.sent == DIFF
    assert second.source == "pr-url"


def test_rerun_needs_a_diff():
    with pytest.raises(PRReviewerError, match="before it had a diff"):
        RecordedRunSource(make_run())


def test_not_a_run_file(tmp_path):
    path = tmp_path / "x.json"
    path.write_text("{}")

    with pytest.raises(PRReviewerError, match="not a saved run"):
        load_run(path)


@pytest.mark.parametrize(("digest", "warned"), [("sha256:new", True), ("sha256:abc", False)])
def test_rerun_warns_when_the_model_has_changed(tmp_path, monkeypatch, capsys, digest, warned):
    monkeypatch.chdir(tmp_path)
    first = make_run()
    _recorded_review(
        FakeSource(DIFF), every_tier(FakeClient()), Settings(), first, None
    )

    client = FakeClient(digest=digest)
    _recorded_review(
        RecordedRunSource(first), every_tier(client), Settings(), make_run(), first
    )

    assert ("the model has changed" in capsys.readouterr().err) is warned


def test_a_run_saved_before_passes_keeps_its_one_call(tmp_path):
    run = make_run()
    old = run.model_dump(mode="json", exclude={"calls"}) | {
        "model_input": "input", "raw_answer": "answer",
        "prompt_tokens": 7, "answer_tokens": 3,
    }
    path = tmp_path / "old.json"
    path.write_text(json.dumps(old))

    [call] = load_run(path).calls

    assert (call.model_input, call.raw_answer) == ("input", "answer")
    assert (call.prompt_tokens, call.answer_tokens, call.too_large) == (7, 3, False)


def test_a_run_that_failed_before_calling_the_model_has_no_calls(tmp_path):
    run = make_run()
    path = tmp_path / "old.json"
    path.write_text(json.dumps(run.model_dump(mode="json", exclude={"calls"})))

    assert load_run(path).calls == []
