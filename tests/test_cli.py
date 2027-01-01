import json
import sys

import pytest

from fakes import FakeClient, every_tier, new_file_diff
from pr_reviewer import cli
from pr_reviewer.cli import _build_parser, _clients, _settings
from pr_reviewer.config import Settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.schema import Tier


def write_config(tmp_path, text: str):
    path = tmp_path / "pr-reviewer.toml"
    path.write_text(text)
    return path


def test_model_flag_replaces_the_model_of_every_tier(tmp_path):
    path = write_config(tmp_path, 'model = "big"\nlight_model = "small"')
    args = _build_parser().parse_args(
        ["review-file", "x.diff", "--config", str(path), "--model", "flag"]
    )

    settings = _settings(args)

    assert (settings.model, settings.light_model) == ("flag", "flag")


def test_a_review_needs_a_model_named_in_the_config_or_flags():
    # None is built in, because the tool isn't tied to one.
    with pytest.raises(PRReviewerError, match="No model is set"):
        _clients(Settings())


@pytest.mark.parametrize(
    ("light_model", "light", "full"),
    [(None, "big", "big"), ("small", "small", "big")],
)
def test_each_tier_gets_its_model(light_model, light, full):
    clients = _clients(Settings(model="big", light_model=light_model))

    assert (clients[Tier.LIGHT].model, clients[Tier.FULL].model) == (light, full)


CODE = ["def pay(total, count):", "    return total / count"]


def answer(start: int, end: int) -> str:
    return json.dumps({"findings": [{
        "file": "app.py", "line_start": start, "line_end": end,
        "category": "correctness", "severity": "high", "confidence": 0.8,
        "evidence": "divides by zero",
    }]})


def run(monkeypatch, capsys, *argv: str, reply: str = '{"findings": []}') -> str:
    monkeypatch.setattr(sys, "argv", ["pr-reviewer", *argv])
    monkeypatch.setattr(cli, "_clients", lambda settings: every_tier(FakeClient(answer=reply)))
    cli.main()
    return capsys.readouterr().out


def test_a_finding_keeps_its_id_across_reviews_until_dismissed(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    diff = tmp_path / "x.diff"

    diff.write_text(new_file_diff(*CODE))
    first = run(monkeypatch, capsys, "review-file", "x.diff", reply=answer(1, 2))
    diff.write_text(new_file_diff("", "", *CODE))
    again = run(monkeypatch, capsys, "review-file", "x.diff", reply=answer(3, 4))
    dismissed = run(monkeypatch, capsys, "dismiss", "1", "--reason", "nit")
    hidden = run(monkeypatch, capsys, "review-file", "x.diff", reply=answer(3, 4))
    listed = run(monkeypatch, capsys, "dismissed")

    assert f"First review of {diff}." in first
    assert "\n#1 new [high/correctness] app.py:1-2" in first
    assert "\n#1 still open [high/correctness] app.py:3-4" in again
    assert dismissed.startswith("Dismissed #1 as nit.")
    assert "divides by zero" not in hidden
    assert "\n1 finding hidden because dismissed before." in hidden
    assert listed.startswith("#1 (nit) [high/correctness] app.py:3-4\n")


def test_dismiss_needs_one_of_the_reasons():
    parser = _build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["dismiss", "1", "--reason", "meh"])
    with pytest.raises(SystemExit):
        parser.parse_args(["dismiss", "1"])
    assert parser.parse_args(["dismiss", "1", "--reason", "wont-fix"]).finding_id == 1
