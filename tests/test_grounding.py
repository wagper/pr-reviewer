import pytest

from pr_reviewer.diff import NumberedFile, ShownLines
from pr_reviewer.grounding import split_grounded
from pr_reviewer.schema import Finding, Side

# Lines 10 and 12 are unchanged; old line 11 was replaced by new line 11.
SHOWN = [NumberedFile(
    path="src/auth.py",
    text="",
    lines=ShownLines(old=frozenset({10, 11, 12}), new=frozenset({10, 11, 12})),
)]
ADDED_ONLY = [NumberedFile(
    path="new.py", text="", lines=ShownLines(old=frozenset(), new=frozenset({1, 2}))
)]


def finding(file="src/auth.py", start=11, end=11, side=Side.NEW) -> Finding:
    return Finding(
        file=file, line_start=start, line_end=end, side=side,
        category="correctness", severity="high", confidence=0.9, evidence="e",
    )


def is_kept(f: Finding, shown=SHOWN) -> bool:
    grounded, rejected = split_grounded([f], shown)
    assert len(grounded) + len(rejected) == 1
    return bool(grounded)


@pytest.mark.parametrize(
    "f",
    [
        finding(),
        finding(start=10, end=12),
        finding(side=Side.OLD),
        finding(file="b/src/auth.py"),
        finding(file="a/src/auth.py", side=Side.OLD),
    ],
)
def test_keeps_findings_on_lines_the_model_was_shown(f):
    assert is_kept(f)


@pytest.mark.parametrize(
    ("f", "shown"),
    [
        (finding(start=13, end=13), SHOWN),
        (finding(start=11, end=13), SHOWN),
        (finding(file="src/other.py"), SHOWN),
        (finding(start=12, end=10), SHOWN),
        (finding(start=1, end=10**9), SHOWN),
        (finding(file="new.py", start=3, end=3, side=Side.OLD), ADDED_ONLY),
    ],
    ids=["after", "partly outside", "other file", "reversed", "huge", "neither side"],
)
def test_rejects_findings_on_lines_the_model_was_not_shown(f, shown):
    assert not is_kept(f, shown)


def test_keeps_the_order_of_findings():
    findings = [finding(start=10, end=10), finding(start=99, end=99), finding(start=12, end=12)]

    grounded, rejected = split_grounded(findings, SHOWN)

    assert [f.line_start for f in grounded] == [10, 12]
    assert [f.line_start for f in rejected] == [99]


def test_corrects_the_side_when_the_lines_exist_only_on_the_other_side():
    old_only = [NumberedFile(
        path="x.py", text="",
        lines=ShownLines(old=frozenset({5, 6}), new=frozenset({5})),
    )]

    [to_old], _ = split_grounded([finding(file="x.py", start=5, end=6)], old_only)
    [to_new], _ = split_grounded(
        [finding(file="new.py", start=1, end=2, side=Side.OLD)], ADDED_ONLY
    )

    assert (to_old.side, to_new.side) == (Side.OLD, Side.NEW)


def test_keeps_the_stated_side_when_both_sides_fit():
    [kept], _ = split_grounded([finding(start=10, end=10, side=Side.OLD)], SHOWN)

    assert kept.side is Side.OLD


@pytest.mark.parametrize("path", ["b/src/auth.py", "a/src/auth.py"])
def test_a_git_prefix_is_corrected_to_the_diffs_path(path):
    # Findings are identified by their file, so it must be the diff's own path.
    [kept], _ = split_grounded([finding(file=path)], SHOWN)

    assert kept.file == "src/auth.py"


def test_a_path_that_really_starts_with_b_is_kept():
    shown = [NumberedFile(
        path="b/x.py", text="", lines=ShownLines(old=frozenset(), new=frozenset({11}))
    )]

    [kept], _ = split_grounded([finding(file="b/x.py")], shown)

    assert kept.file == "b/x.py"
