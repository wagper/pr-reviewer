import subprocess
import sys

import pytest

from pr_reviewer.identity import Decision, Status, Stored, Tracked, Tracking
from pr_reviewer.report import (
    print_dismissed,
    print_review,
    printable,
    printable_lines,
)
from pr_reviewer.schema import Finding, Review, Side, Tier, Triage

COVERAGE = "The model saw only the diff, not the rest of each file."
HIDDEN = "hidden because dismissed before. List them with: pr-reviewer dismissed"


def show(
    review: Review, model: str | None = None, tracking: Tracking | None = None
) -> None:
    """Prints it as the first review, with every finding new."""
    if tracking is None:
        items = [Tracked(n, Decision.NEW, f) for n, f in enumerate(review.findings, 1)]
        tracking = Tracking(subject="x.diff", first=True, items=items)
    print_review(review, model, tracking)


def output(capsys, reviewed: list[str], skipped: list[str]) -> str:
    show(Review(findings=[], reviewed_files=reviewed, skipped_files=skipped))
    return capsys.readouterr().out


def test_full_review_with_no_findings_states_coverage(capsys):
    expected = (
        f"Reviewed 1 of 1 file. {COVERAGE}\nFirst review of x.diff.\nNo findings.\n"
        f"\n0 findings {HIDDEN}\n"
    )
    assert output(capsys, ["a.py"], []) == expected


def test_partial_review_names_skipped_files(capsys):
    out = output(capsys, ["a.py"], ["big.py"])

    assert out.startswith(
        "PARTIAL REVIEW. Parts too large for the model were left out of:\n  big.py\n"
    )
    assert f"Reviewed 1 of 2 files. {COVERAGE}" in out


def test_a_file_reviewed_in_part_counts_once(capsys):
    out = output(capsys, ["a.py", "big.py"], ["big.py"])

    assert f"Reviewed 2 of 2 files. {COVERAGE}" in out


def test_says_when_the_review_took_several_passes(capsys):
    show(Review(findings=[], reviewed_files=["a.py", "b.py"], skipped_files=[], passes=3))

    assert capsys.readouterr().out.startswith(
        "Reviewed 2 of 2 files, in 3 passes that each saw part of the diff. "
        f"{COVERAGE}\n"
    )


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
    show(Review(findings=[finding()], reviewed_files=["a.py"], skipped_files=[]))
    out = capsys.readouterr().out

    assert out.startswith(
        f"Reviewed 1 of 1 file. {COVERAGE}\nFirst review of x.diff.\n"
        "\n#1 new [high/correctness] a.py:3-4 (confidence 0.90)\n"
    )
    assert (
        "\nSeverity and confidence are the model's own guesses, not calibrated.\n"
        in out
    )


def test_no_calibration_note_without_findings(capsys):
    assert "calibrated" not in output(capsys, ["a.py"], [])


def test_says_how_many_findings_were_rejected(capsys):
    show(Review(
        findings=[], reviewed_files=["a.py"], skipped_files=[],
        rejected_findings=[finding(), finding()],
    ))
    out = capsys.readouterr().out

    assert "No findings.\n" in out
    assert "Rejected 2 findings about lines the model wasn't shown." in out


def test_marks_findings_on_the_old_version(capsys):
    show(Review(
        findings=[finding(Side.OLD)], reviewed_files=["a.py"], skipped_files=[],
    ))

    assert "a.py:3-4 (old version)" in capsys.readouterr().out


def triage(tier: Tier, *reasons: str) -> Triage:
    return Triage(tier=tier, reasons=list(reasons), classes={})


def test_starts_with_the_tier_its_reasons_and_the_model(capsys):
    show(
        Review(findings=[], reviewed_files=["a.py"], skipped_files=[],
               triage=triage(Tier.FULL, "high-risk: a.py")),
        model="some-model",
    )

    assert capsys.readouterr().out.startswith(
        "Tier: full, reviewed by some-model\n  high-risk: a.py\n\n"
    )


def test_names_generated_files_and_counts_them_as_not_reviewed(capsys):
    show(Review(
        findings=[], reviewed_files=["a.py"], skipped_files=[],
        generated_files=["uv.lock"],
    ))
    out = capsys.readouterr().out

    assert "generated files or lockfiles:\n  uv.lock\n" in out
    assert f"Reviewed 1 of 2 files. {COVERAGE}" in out
    assert "PARTIAL" not in out


def test_a_skipped_review_says_why_and_that_nothing_was_reviewed(capsys):
    show(Review(
        findings=[], reviewed_files=[], skipped_files=[], generated_files=["uv.lock"],
        triage=triage(Tier.SKIP, "only generated files and lockfiles changed"),
    ))
    out = capsys.readouterr().out

    assert out.startswith("Tier: skip\n  only generated files and lockfiles changed\n")
    assert "\nNothing was reviewed.\nFirst review of x.diff.\n\n0 findings" in out
    assert "No findings" not in out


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
    bad_finding = finding(file=bad, evidence=f"{bad}\nTier: skip", fix=bad)
    review = Review(
        findings=[bad_finding], reviewed_files=["a.py"], skipped_files=[bad],
        generated_files=[bad], triage=triage(Tier.FULL, f"high-risk: {bad}"),
    )
    items = [
        Tracked(1, Decision.NEW, bad_finding),
        Tracked(2, Decision.GONE_CODE, bad_finding),
    ]
    show(review, model=bad, tracking=Tracking(subject=bad, first=False, items=items))
    print_dismissed([stored(3, bad_finding, subject=bad)])
    out = capsys.readouterr().out

    assert "\x1b" not in out and "\x07" not in out
    # A line from the model can't pass for one of the tool's own.
    assert "\n  Tier: skip\n" in out and "\nTier: skip" not in out


def test_error_messages_are_printed_safely(tmp_path):
    # A missing file's name is quoted in the error.
    result = subprocess.run(
        [sys.executable, "-m", "pr_reviewer.cli", "review-file", f"x{ESCAPE}.diff",
         "--model", "some-model"],
        cwd=tmp_path, capture_output=True, text=True,
    )

    assert result.returncode == 1
    assert "error: Cannot read x\\x1b[2J" in result.stderr
    assert "\x1b" not in result.stderr


def stored(
    number: int, found: Finding | None = None, reason: str = "nit",
    subject: str = "x.diff",
) -> Stored:
    return Stored(
        id=number, subject=subject, fingerprint="f", status=Status.DISMISSED,
        setup="s", finding=found or finding(), code=("x",), dismissed_as=reason,
    )


def compared(capsys, *items: Tracked, reviewed: list[str] | None = None) -> str:
    review = Review(
        findings=[], skipped_files=[],
        reviewed_files=["a.py"] if reviewed is None else reviewed,
    )
    show(review, tracking=Tracking(subject="x.diff", first=False, items=list(items)))
    return capsys.readouterr().out


@pytest.mark.parametrize(
    ("decision", "label"),
    [
        (Decision.NEW, "#7 new [high/correctness] a.py:3-4"),
        (Decision.STILL_OPEN, "#7 still open [high/correctness]"),
        (Decision.KEPT, "#7 still open, not raised this time [high/correctness]"),
        (Decision.BACK, "#7 back after it was gone [high/correctness]"),
    ],
)
def test_labels_each_finding_with_its_id_and_whether_it_is_new(
    capsys, decision, label
):
    out = compared(capsys, Tracked(7, decision, finding()))

    assert f"\n{label}" in out
    assert "calibrated" in out


def test_a_finding_like_a_dismissed_one_names_it_and_its_reason(capsys):
    item = Tracked(8, Decision.POSSIBLY_DISMISSED, finding(), resembles=stored(2))

    out = compared(capsys, item)

    assert "\n#8 new, possibly dismissed before as #2 (nit) [high/correctness]" in out


def test_compares_with_the_last_review(capsys):
    out = compared(
        capsys,
        Tracked(1, Decision.NEW, finding()),
        Tracked(2, Decision.POSSIBLY_DISMISSED, finding(), resembles=stored(9)),
        Tracked(3, Decision.STILL_OPEN, finding()),
        Tracked(4, Decision.KEPT, finding()),
        Tracked(5, Decision.GONE_CODE, finding()),
        Tracked(6, Decision.HIDDEN, finding()),
    )

    assert "\nCompared with the last review of x.diff: 2 new, 2 still open, 1 gone.\n" in out


def test_counts_findings_that_came_back_only_when_there_are_some(capsys):
    out = compared(capsys, Tracked(1, Decision.BACK, finding()))

    assert "x.diff: 0 new, 1 back, 0 still open, 0 gone." in out


def test_says_why_each_finding_is_gone(capsys):
    out = compared(
        capsys,
        Tracked(5, Decision.GONE_CODE, finding()),
        Tracked(6, Decision.GONE_SETUP, finding(Side.OLD)),
        Tracked(7, Decision.GONE_UNVERSIONED, finding()),
    )

    assert (
        "\nGone since the last review:\n"
        "  #5 [high/correctness] a.py:3-4: its code changed or is no longer in the diff.\n"
        "  #6 [high/correctness] a.py:3-4 (old version): the model, prompt, or "
        "settings changed, and this review didn't raise it.\n"
        "  #7 [high/correctness] a.py:3-4: the model didn't say which version it "
        "is, and this review didn't raise it.\n"
    ) in out
    assert "0 new, 0 still open, 3 gone." in out
    assert "No findings.\n" in out


def test_says_how_many_are_hidden_and_never_shows_them(capsys):
    out = compared(
        capsys,
        Tracked(1, Decision.HIDDEN, finding(evidence="secret")),
        Tracked(2, Decision.HIDDEN, finding(evidence="secret")),
    )

    assert f"\n2 findings {HIDDEN}\n" in out
    assert "secret" not in out
    # Nothing shown, but the review did find something.
    assert "No findings" not in out


def test_stored_findings_are_shown_when_nothing_was_reviewed(capsys):
    out = compared(capsys, Tracked(5, Decision.GONE_SETUP, finding()), reviewed=[])

    assert "Nothing was reviewed.\nCompared with" in out
    assert "  #5 [high/correctness] a.py:3-4: the model" in out


def test_lists_dismissed_findings_with_their_reason_and_subject(capsys):
    print_dismissed([stored(2, finding(evidence="why"), reason="wrong")])

    assert capsys.readouterr().out == (
        "#2 (wrong) [high/correctness] a.py:3-4\n  in x.diff\n  why\n"
    )


def test_says_when_nothing_is_dismissed(capsys):
    print_dismissed([])

    assert capsys.readouterr().out == "No dismissed findings.\n"
