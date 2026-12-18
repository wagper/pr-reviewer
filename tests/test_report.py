from pr_reviewer.report import print_review
from pr_reviewer.schema import Finding, Review, Side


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
