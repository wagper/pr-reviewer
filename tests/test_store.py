import sqlite3

import pytest

from fakes import make_run, new_file_diff
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.identity import Decision, Status
from pr_reviewer.runs import RunRecord
from pr_reviewer.schema import Category, DismissReason, Finding, Review
from pr_reviewer.store import FindingStore

REPO = "github.com/o/r"
SUBJECT = "https://github.com/o/r/pull/1"
CODE = ["def pay(total, count):", "    return total / count"]


@pytest.fixture
def store(tmp_path) -> FindingStore:
    return FindingStore(tmp_path / "runs" / "findings.db")


def run_of(
    *lines: str, model: str = "m", source: str = SUBJECT, repository: str = REPO
) -> RunRecord:
    run = make_run()
    run.diff = new_file_diff(*lines)
    run.source, run.repository = source, repository
    run.model, run.model_digest = model, "sha256:d"
    return run


def finding(
    start: int = 1, end: int = 2, category: Category = Category.CORRECTNESS,
    evidence: str = "divides by zero",
) -> Finding:
    return Finding(
        file="app.py", line_start=start, line_end=end, category=category,
        severity="high", confidence=0.8, evidence=evidence,
    )


def review(*findings: Finding) -> Review:
    return Review(findings=list(findings), reviewed_files=["app.py"], skipped_files=[])


def decisions(tracking) -> list[tuple[Decision, int]]:
    return [(item.decision, item.id) for item in tracking.items]


def test_blank_lines_inserted_above_a_finding_dont_make_it_new(store):
    first = store.record(run_of(*CODE), review(finding(1, 2)))
    [(_, number)] = decisions(first)

    again = store.record(
        run_of("", "", *CODE), review(finding(3, 4, evidence="count can be 0"))
    )

    assert decisions(first) == [(Decision.NEW, number)]
    assert decisions(again) == [(Decision.STILL_OPEN, number)]
    # It reads as the model says it now.
    assert again.items[0].finding.evidence == "count can be 0"


def test_a_finding_not_raised_again_on_unchanged_code_stays_open_where_it_moved(store):
    store.record(run_of(*CODE), review(finding(1, 2)))

    again = store.record(run_of("", "", *CODE), review())

    [kept] = again.items
    assert kept.decision is Decision.KEPT
    assert (kept.finding.line_start, kept.finding.line_end) == (3, 4)


def test_a_finding_whose_code_changed_is_gone_and_can_come_back(store):
    store.record(run_of(*CODE), review(finding()))
    gone = store.record(run_of(CODE[0], "    return total // count"), review())

    back = store.record(run_of(*CODE), review(finding()))

    assert [item.decision for item in gone.items] == [Decision.GONE_CODE]
    assert decisions(back) == [(Decision.BACK, gone.items[0].id)]


def test_another_model_has_to_raise_a_finding_itself(store):
    store.record(run_of(*CODE), review(finding()))

    other = store.record(run_of(*CODE, model="other"), review())

    assert [item.decision for item in other.items] == [Decision.GONE_SETUP]


def test_a_model_that_doesnt_say_its_version_keeps_nothing_open(store):
    unversioned = run_of(*CODE)
    unversioned.model_digest = None
    [raised] = store.record(unversioned, review(finding())).items

    again = run_of(*CODE)
    again.model_digest = None
    gone = store.record(again, review())
    back = store.record(run_of(*CODE), review(finding()))

    assert [item.decision for item in gone.items] == [Decision.GONE_UNVERSIONED]
    assert decisions(back) == [(Decision.BACK, raised.id)]


def test_says_whether_it_is_the_first_review_of_its_subject(store):
    # Even when the first review found nothing.
    assert store.record(run_of(*CODE), review()).first
    assert not store.record(run_of(*CODE), review()).first
    assert store.record(run_of(*CODE, source="other"), review()).first


def test_the_same_code_in_another_repository_is_a_different_finding(store):
    store.record(run_of(*CODE), review(finding()))

    other = store.record(run_of(*CODE, repository="github.com/o/x"), review(finding()))

    assert [item.decision for item in other.items] == [Decision.NEW]


def test_a_dismissed_finding_stays_hidden_while_its_code_is_the_same(store):
    [item] = store.record(run_of(*CODE), review(finding())).items

    dismissed = store.dismiss(item.id, DismissReason.NIT)
    again = store.record(run_of("", *CODE), review(finding(2, 3)))

    assert (dismissed.status, dismissed.dismissed_as) == (Status.DISMISSED, "nit")
    assert decisions(again) == [(Decision.HIDDEN, item.id)]
    assert [stored.id for stored in store.dismissed()] == [item.id]


def test_dismissing_one_of_two_problems_on_the_same_code_leaves_the_other(store):
    first, second = store.record(
        run_of(*CODE), review(finding(), finding(evidence="rounds wrongly"))
    ).items

    store.dismiss(first.id, DismissReason.WRONG)
    again = store.record(run_of(*CODE), review(finding(), finding()))

    assert decisions(again) == [
        (Decision.HIDDEN, first.id),
        (Decision.STILL_OPEN, second.id),
    ]


def test_another_category_on_dismissed_code_names_the_dismissed_finding(store):
    [item] = store.record(run_of(*CODE), review(finding())).items
    store.dismiss(item.id, DismissReason.WONT_FIX)

    [shown] = store.record(
        run_of(*CODE), review(finding(category=Category.SECURITY))
    ).items

    assert shown.decision is Decision.POSSIBLY_DISMISSED
    assert shown.id != item.id
    assert shown.resembles is not None
    assert (shown.resembles.id, shown.resembles.dismissed_as) == (item.id, "wont-fix")


def test_every_decision_is_logged_with_the_run(store):
    first = run_of(*CODE)
    [item] = store.record(first, review(finding())).items
    second = run_of(*CODE, model="other")
    store.record(second, review(finding(category=Category.SECURITY)))

    with sqlite3.connect(store.path) as db:
        rows = db.execute(
            "SELECT run_id, finding_id, decision, sighting FROM decisions ORDER BY rowid"
        ).fetchall()

    assert rows == [
        (first.id, item.id, "new", 0),
        (second.id, item.id + 1, "new", 0),
        (second.id, item.id, "gone, setup changed", None),
    ]


def test_a_failed_record_stores_nothing(store):
    run = run_of(*CODE)
    store.record(run, review())

    # The same run can't be recorded twice, which fails at the very end.
    with pytest.raises(PRReviewerError, match="Cannot use"):
        store.record(run, review(finding()))

    again = store.record(run_of(*CODE), review(finding()))
    assert [item.decision for item in again.items] == [Decision.NEW]


def test_dismissing_a_finding_that_doesnt_exist(store):
    with pytest.raises(PRReviewerError, match="No findings have been stored"):
        store.dismiss(1, DismissReason.NIT)

    store.record(run_of(*CODE), review())
    with pytest.raises(PRReviewerError, match="There is no finding #99"):
        store.dismiss(99, DismissReason.NIT)


def test_listing_dismissed_findings_doesnt_create_the_database(store):
    assert store.dismissed() == []
    assert not store.path.exists()


def test_the_database_is_kept_out_of_git(store):
    store.record(run_of(*CODE), review())

    assert (store.path.parent / ".gitignore").read_text() == "*\n"


def test_refuses_a_database_from_a_newer_version(store):
    store.record(run_of(*CODE), review())
    with sqlite3.connect(store.path) as db:
        db.execute("PRAGMA user_version = 99")

    with pytest.raises(PRReviewerError, match="newer version"):
        store.record(run_of(*CODE), review())
