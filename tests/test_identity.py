import pytest

from fakes import new_file_diff
from pr_reviewer.diff import NumberedFile, number_lines, split_by_file
from pr_reviewer.identity import (
    Decision,
    Place,
    Sighting,
    Status,
    Stored,
    code_at,
    fingerprint,
    locate,
    match,
    normalised,
    review_setup,
)
from pr_reviewer.schema import Category, Finding, Side

REPO = "github.com/o/r"
CODE = ["def pay(total, count):", "    return total / count"]


def added(*lines: str, path: str = "app.py") -> list[NumberedFile]:
    return [number_lines(f) for f in split_by_file(new_file_diff(*lines, path=path))]


def finding(
    start: int = 1, end: int = 2, category: Category = Category.CORRECTNESS,
    evidence: str = "divides by zero", side: Side = Side.NEW, file: str = "app.py",
) -> Finding:
    return Finding(
        file=file, line_start=start, line_end=end, side=side, category=category,
        severity="high", confidence=0.8, evidence=evidence,
    )


def print_of(found: Finding, files: list[NumberedFile], repo: str = REPO) -> str:
    return fingerprint(repo, found, code_at(found, files))


# Fingerprint


def test_blank_lines_above_dont_change_the_fingerprint():
    before = print_of(finding(1, 2), added(*CODE))
    after = print_of(finding(4, 5), added("", "", "", *CODE))

    assert before == after


def test_moving_the_code_down_doesnt_change_the_fingerprint():
    after = print_of(finding(3, 4), added("import math", "", *CODE))

    assert print_of(finding(1, 2), added(*CODE)) == after


def test_blank_lines_inside_and_re_indenting_dont_change_it():
    reformatted = added("def pay(total,  count):", "", "        return total / count")

    assert print_of(finding(1, 3), reformatted) == print_of(finding(1, 2), added(*CODE))


def test_the_wording_category_and_side_dont_change_it():
    files = added(*CODE)
    reworded = finding(category=Category.SECURITY, evidence="count may be 0",
                       side=Side.OLD)

    assert fingerprint(REPO, reworded, code_at(finding(), files)) == print_of(
        finding(), files
    )


@pytest.mark.parametrize(
    ("other", "repo"),
    [
        (lambda: (finding(), added(CODE[0], "    return total // count")), REPO),
        (lambda: (finding(file="b.py"), added(*CODE, path="b.py")), REPO),
        (lambda: (finding(), added(*CODE)), "github.com/o/other"),
        (lambda: (finding(1, 1), added(*CODE)), REPO),
    ],
    ids=["other code", "other file", "other repository", "less of the code"],
)
def test_different_code_file_or_repository_change_it(other, repo):
    found, files = other()

    assert print_of(found, files, repo) != print_of(finding(), added(*CODE))


def test_normalised_drops_blank_lines_and_collapses_spacing():
    assert normalised(["  a  =  1 ", "", "   ", "\tb(x,\t y)"]) == ("a = 1", "b(x, y)")


def test_code_at_joins_sections_of_the_same_file():
    first, second = added("x = 1")[0], added("", "y = 2")[0]
    files = [first, NumberedFile(
        path="app.py", text="", lines=second.lines, new_code={2: "y = 2"}
    )]

    assert code_at(finding(1, 2), files) == ("x = 1", "y = 2")


# Locate


def test_locate_finds_code_that_moved():
    files = added("", "", *CODE)

    assert locate(normalised(CODE), "app.py", Side.NEW, files) == Place(Side.NEW, 3, 4)


def test_locate_ignores_blank_lines_inside_the_code():
    files = added(CODE[0], "", CODE[1])

    assert locate(normalised(CODE), "app.py", Side.NEW, files) == Place(Side.NEW, 1, 3)


def test_locate_needs_all_of_the_code_shown_together():
    diff = (
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n"
        f"@@ -1 +1 @@\n {CODE[0]}\n@@ -9 +9 @@\n {CODE[1]}\n"
    )
    files = [number_lines(f) for f in split_by_file(diff)]

    assert locate(normalised(CODE), "app.py", Side.NEW, files) is None


@pytest.mark.parametrize(
    ("code", "path"),
    [(("gone()",), "app.py"), (normalised(CODE), "other.py"), ((), "app.py")],
    ids=["code not there", "other file", "no code"],
)
def test_locate_returns_none_when_the_code_isnt_in_the_diff(code, path):
    assert locate(code, path, Side.NEW, added(*CODE)) is None


def test_locate_looks_on_the_other_side_too():
    files = added(*CODE)

    assert locate(normalised(CODE), "app.py", Side.OLD, files) == Place(Side.NEW, 1, 2)


def test_locate_prefers_the_side_it_was_on():
    diff = (
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n"
        "@@ -1 +1,3 @@\n-x = 1\n+y = 2\n+z = 3\n+x = 1\n"
    )
    files = [number_lines(f) for f in split_by_file(diff)]

    assert locate(("x = 1",), "app.py", Side.OLD, files) == Place(Side.OLD, 1, 1)
    assert locate(("x = 1",), "app.py", Side.NEW, files) == Place(Side.NEW, 3, 3)


# Setup


@pytest.mark.parametrize(
    "changed",
    [
        ("other", "d", "p", "s"),
        ("m", "other", "p", "s"),
        ("m", "d", "other", "s"),
        ("m", "d", "p", "other"),
    ],
    ids=["model", "digest", "prompt", "settings"],
)
def test_setup_changes_with_the_model_its_digest_the_prompt_and_settings(changed):
    assert review_setup(*changed) != review_setup("m", "d", "p", "s")


def test_setup_is_the_same_for_the_same_review():
    assert review_setup("m", "d", "p", "s") == review_setup("m", "d", "p", "s")


def test_setup_is_unknown_when_the_model_doesnt_say_its_version():
    assert review_setup("m", None, "p", "s") is None


def test_a_review_without_a_model_has_a_setup_of_its_own():
    assert review_setup(None, None, "p", "s") not in (None, review_setup("m", "d", "p", "s"))


# Match

SUBJECT = "https://github.com/o/r/pull/1"
SETUP = "setup"


def sighting(category: Category = Category.CORRECTNESS, fp: str = "fp") -> Sighting:
    return Sighting(finding(category=category), fp, ("code",))


def stored(
    number: int, status: Status = Status.OPEN,
    category: Category = Category.CORRECTNESS, subject: str = SUBJECT,
    fp: str = "fp", setup: str = SETUP,
) -> Stored:
    return Stored(
        id=number, subject=subject, fingerprint=fp, status=status, setup=setup,
        finding=finding(category=category), code=("code",),
        dismissed_as="nit" if status is Status.DISMISSED else None,
    )


HERE = Place(Side.NEW, 5, 6)


def decide(sightings, known, where=lambda stored: HERE):
    found = match(sightings, known, SUBJECT, SETUP, where)
    return [
        (m.decision, m.stored.id if m.stored else None) for m in found
    ]


def test_a_finding_nobody_has_seen_is_new():
    assert decide([sighting()], []) == [(Decision.NEW, None)]


def test_the_same_code_and_category_is_still_open():
    assert decide([sighting()], [stored(1)]) == [(Decision.STILL_OPEN, 1)]


def test_a_gone_finding_raised_again_is_back():
    assert decide([sighting()], [stored(1, Status.GONE)]) == [(Decision.BACK, 1)]


def test_another_category_on_the_same_code_is_new():
    # The stored one isn't raised, so it stays open on unchanged code.
    assert decide([sighting(Category.SECURITY)], [stored(1)]) == [
        (Decision.NEW, None),
        (Decision.KEPT, 1),
    ]


def test_two_problems_on_the_same_line_each_keep_their_own_id():
    known = [stored(1), stored(2, category=Category.SECURITY)]
    sightings = [sighting(Category.SECURITY), sighting()]

    assert decide(sightings, known) == [
        (Decision.STILL_OPEN, 2),
        (Decision.STILL_OPEN, 1),
    ]


def test_a_stored_finding_matches_only_one_new_finding():
    assert decide([sighting(), sighting()], [stored(1)]) == [
        (Decision.STILL_OPEN, 1),
        (Decision.NEW, None),
    ]


def test_a_dismissed_finding_raised_again_is_hidden():
    assert decide([sighting()], [stored(1, Status.DISMISSED)]) == [
        (Decision.HIDDEN, 1)
    ]


def test_another_category_on_dismissed_code_is_shown_as_possibly_dismissed():
    known = [stored(1, Status.DISMISSED)]

    assert decide([sighting(Category.SECURITY)], known) == [
        (Decision.POSSIBLY_DISMISSED, 1)
    ]


def test_a_second_raise_of_a_dismissed_finding_is_shown_as_possibly_dismissed():
    known = [stored(1, Status.DISMISSED)]

    assert decide([sighting(), sighting()], known) == [
        (Decision.HIDDEN, 1),
        (Decision.POSSIBLY_DISMISSED, 1),
    ]


def test_a_finding_dismissed_in_another_pull_request_is_hidden():
    known = [stored(1, Status.DISMISSED, subject="other")]

    assert decide([sighting()], known) == [(Decision.HIDDEN, 1)]


def test_a_finding_open_in_another_pull_request_is_new_here():
    known = [stored(1, subject="other")]

    assert decide([sighting()], known) == [(Decision.NEW, None)]


def test_this_subjects_own_finding_comes_before_another_subjects_dismissed_one():
    known = [stored(1, Status.DISMISSED, subject="other"), stored(2)]

    assert decide([sighting()], known) == [(Decision.STILL_OPEN, 2)]


def test_dismissed_comes_first_when_two_problems_share_code_and_category():
    # #1 was dismissed and #2 wasn't. Only one is raised, and there's no
    # telling which, so #2 stays open rather than take #1's wording.
    known = [stored(1, Status.DISMISSED), stored(2)]

    assert decide([sighting()], known) == [(Decision.HIDDEN, 1), (Decision.KEPT, 2)]


def test_an_open_finding_not_raised_on_unchanged_code_is_kept_where_it_is_now():
    [kept] = match([], [stored(1)], SUBJECT, SETUP, lambda stored: HERE)

    assert (kept.decision, kept.place) == (Decision.KEPT, HERE)


def test_an_open_finding_whose_code_is_gone_is_gone():
    assert decide([], [stored(1)], where=lambda stored: None) == [
        (Decision.GONE_CODE, 1)
    ]


def test_an_open_finding_from_another_setup_is_gone_unless_raised_again():
    assert decide([], [stored(1, setup="other")]) == [(Decision.GONE_SETUP, 1)]
    assert decide([sighting()], [stored(1, setup="other")]) == [
        (Decision.STILL_OPEN, 1)
    ]


def test_nothing_is_kept_when_the_model_doesnt_say_its_version():
    found = match([], [stored(1)], SUBJECT, None, lambda stored: HERE)

    assert [(m.decision, m.stored.id) for m in found] == [(Decision.GONE_UNVERSIONED, 1)]


def test_gone_code_is_reported_before_a_setup_change():
    known = [stored(1, setup="other")]

    assert decide([], known, where=lambda stored: None) == [(Decision.GONE_CODE, 1)]


@pytest.mark.parametrize("status", [Status.GONE, Status.DISMISSED])
def test_only_open_findings_can_be_kept_or_gone(status):
    assert decide([], [stored(1, status)]) == []


def test_other_subjects_findings_are_left_alone():
    assert decide([], [stored(1, subject="other")]) == []
