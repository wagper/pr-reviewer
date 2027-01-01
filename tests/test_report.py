import subprocess
import sys

import pytest

from pr_reviewer.report import print_review, printable, printable_lines
from pr_reviewer.schema import Finding, Review, Side, Tier, Triage

COVERAGE = "The model saw only the diff, not the rest of each file."


def output(capsys, reviewed: list[str], skipped: list[str]) -> str:
    print_review(Review(findings=[], reviewed_files=reviewed, skipped_files=skipped))
    return capsys.readouterr().out


def test_full_review_with_no_findings_states_coverage(capsys):
    expected = f"Reviewed 1 of 1 file. {COVERAGE}\nNo findings.\n"
    assert output(capsys, ["a.py"], []) == expected


def test_partial_review_names_skipped_files(capsys):
    out = output(capsys, ["a.py"], ["big.py"])

    assert out.startswith("PARTIAL REVIEW. Too large for the model:\n  big.py\n")
    assert f"Reviewed 1 of 2 files. {COVERAGE}" in out


def test_nothing_reviewed_is_not_reported_as_no_findings(capsys):
    out = output(capsys, [], ["huge.py"])

    assert "Nothing was reviewed." in out
    assert "No findings" not in out


def finding(
    side: Side = Side.NEW, file: str = "a.py", evidence: str = "e",
    fix: str | None = None,
) -> Finding:
    return Finding(
        file=file, line_start=3, line_end=4, side=side, category="correctness",
        severity="high", confidence=0.9, evidence=evidence, suggested_fix=fix,
    )


def test_coverage_is_stated_when_there_are_findings_too(capsys):
    print_review(
        Review(findings=[finding()], reviewed_files=["a.py"], skipped_files=[])
    )
    out = capsys.readouterr().out

    assert out.startswith(f"Reviewed 1 of 1 file. {COVERAGE}\n\n[high/correctness]")
    assert out.endswith(
        "\nSeverity and confidence are the model's own guesses, not calibrated.\n"
    )


def test_no_calibration_note_without_findings(capsys):
    assert "calibrated" not in output(capsys, ["a.py"], [])


def test_says_how_many_findings_were_rejected(capsys):
    print_review(Review(
        findings=[], reviewed_files=["a.py"], skipped_files=[],
        rejected_findings=[finding(), finding()],
    ))
    out = capsys.readouterr().out

    assert "No findings.\n" in out
    assert "Rejected 2 findings about lines the model wasn't shown." in out


def test_marks_findings_on_the_old_version(capsys):
    print_review(Review(
        findings=[finding(Side.OLD)], reviewed_files=["a.py"], skipped_files=[],
    ))

    assert "a.py:3-4 (old version)" in capsys.readouterr().out


def triage(tier: Tier, *reasons: str) -> Triage:
    return Triage(tier=tier, reasons=list(reasons), classes={})


def test_starts_with_the_tier_its_reasons_and_the_model(capsys):
    print_review(
        Review(findings=[], reviewed_files=["a.py"], skipped_files=[],
               triage=triage(Tier.FULL, "high-risk: a.py")),
        model="gemma3",
    )

    assert capsys.readouterr().out.startswith(
        "Tier: full, reviewed by gemma3\n  high-risk: a.py\n\n"
    )


def test_names_generated_files_and_counts_them_as_not_reviewed(capsys):
    print_review(Review(
        findings=[], reviewed_files=["a.py"], skipped_files=[],
        generated_files=["uv.lock"],
    ))
    out = capsys.readouterr().out

    assert "generated files or lockfiles:\n  uv.lock\n" in out
    assert f"Reviewed 1 of 2 files. {COVERAGE}" in out
    assert "PARTIAL" not in out


def test_a_skipped_review_says_why_and_that_nothing_was_reviewed(capsys):
    print_review(Review(
        findings=[], reviewed_files=[], skipped_files=[], generated_files=["uv.lock"],
        triage=triage(Tier.SKIP, "only generated files and lockfiles changed"),
    ))
    out = capsys.readouterr().out

    assert out.startswith("Tier: skip\n  only generated files and lockfiles changed\n")
    assert out.endswith("Nothing was reviewed.\n")


ESCAPE = "\x1b[2J\x1b]0;pwned\x07"


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        (ESCAPE, "\\x1b[2J\\x1b]0;pwned\\x07"),
        ("ok\rfake", "ok\\x0dfake"),
        ("a\nb", "a\\x0ab"),
        ("admin\u202egnp.py", "admin\\u202egnp.py"),  # reads backwards
        ("tag\U000e0041", "tag\\U000e0041"),
        ("tab\tand ünïcödé", "tab\tand ünïcödé"),
    ],
)
def test_printable_shows_hidden_characters_as_escapes(text, shown):
    assert printable(text) == shown


def test_printable_lines_keeps_line_breaks_and_indents_them():
    assert printable_lines("one\ntwo\x1b", "  ") == "one\n  two\\x1b"


def test_nothing_from_the_diff_or_the_model_reaches_the_terminal_raw(capsys):
    bad = f"x{ESCAPE}"
    print_review(Review(
        findings=[finding(file=bad, evidence=f"{bad}\nTier: skip", fix=bad)],
        reviewed_files=["a.py"], skipped_files=[bad], generated_files=[bad],
        triage=triage(Tier.FULL, f"high-risk: {bad}"),
    ), model=bad)
    out = capsys.readouterr().out

    assert "\x1b" not in out and "\x07" not in out
    # A line from the model can't pass for one of the tool's own.
    assert "\n  Tier: skip\n" in out and "\nTier: skip" not in out


def test_error_messages_are_printed_safely(tmp_path):
    # A missing file's name is quoted in the error.
    result = subprocess.run(
        [sys.executable, "-m", "pr_reviewer.cli", "review-file", f"x{ESCAPE}.diff"],
        cwd=tmp_path, capture_output=True, text=True,
    )

    assert result.returncode == 1
    assert "error: Cannot read x\\x1b[2J" in result.stderr
    assert "\x1b" not in result.stderr
