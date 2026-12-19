from pr_reviewer.report import print_review
from pr_reviewer.schema import Finding, Review, Side, Tier, Triage


def output(capsys, reviewed: list[str], skipped: list[str]) -> str:
    print_review(Review(findings=[], reviewed_files=reviewed, skipped_files=skipped))
    return capsys.readouterr().out


def test_full_review_with_no_findings_states_coverage(capsys):
    assert output(capsys, ["a.py"], []) == "No findings. Files reviewed: 1 of 1.\n"


def test_partial_review_names_skipped_files(capsys):
    out = output(capsys, ["a.py"], ["uv.lock"])

    assert out.startswith("PARTIAL REVIEW: 1 of 2 files reviewed.")
    assert "uv.lock" in out


def test_nothing_reviewed_is_not_reported_as_no_findings(capsys):
    out = output(capsys, [], ["huge.py"])

    assert "Nothing was reviewed." in out
    assert "No findings" not in out


def finding(side: Side = Side.NEW) -> Finding:
    return Finding(
        file="a.py", line_start=3, line_end=4, side=side,
        category="correctness", severity="high", confidence=0.9, evidence="e",
    )


def test_says_how_many_findings_were_rejected(capsys):
    print_review(Review(
        findings=[], reviewed_files=["a.py"], skipped_files=[],
        rejected_findings=[finding(), finding()],
    ))
    out = capsys.readouterr().out

    assert out.startswith("No findings.")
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
    assert "No findings. Files reviewed: 1 of 2." in out
    assert "PARTIAL" not in out


def test_a_skipped_review_says_why_and_that_nothing_was_reviewed(capsys):
    print_review(Review(
        findings=[], reviewed_files=[], skipped_files=[], generated_files=["uv.lock"],
        triage=triage(Tier.SKIP, "only generated files and lockfiles changed"),
    ))
    out = capsys.readouterr().out

    assert out.startswith("Tier: skip\n  only generated files and lockfiles changed\n")
    assert out.endswith("Nothing was reviewed.\n")
