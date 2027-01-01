"""Keeps findings between reviews, so a new review can say what is new, still
open, or gone. Stored in SQLite next to the saved runs. ADR-0002 §5.7."""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pr_reviewer.diff import NumberedFile, number_lines, split_by_file
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.identity import (
    Decision,
    Match,
    Sighting,
    Status,
    Stored,
    Tracked,
    Tracking,
    code_at,
    fingerprint,
    locate,
    match,
    review_setup,
)
from pr_reviewer.runs import RUNS_DIR, RunRecord, private_folder
from pr_reviewer.schema import DismissReason, Finding, Review
from pr_reviewer.sources.base import LOCAL

DATABASE = RUNS_DIR / "findings.db"
VERSION = 1

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS findings (
    -- Its own ID: two findings can share a fingerprint. Step 8 records what
    -- it posted by this ID (ADR-0002 §5.8).
    id INTEGER PRIMARY KEY,
    repository TEXT NOT NULL,
    subject TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    status TEXT NOT NULL,
    dismissed_as TEXT,
    dismissed_at TEXT,
    -- Null when the model didn't say which version it is.
    setup TEXT,
    -- The latest wording, as JSON, and the normalised code it points at.
    finding TEXT NOT NULL,
    code TEXT NOT NULL,
    first_run TEXT NOT NULL,
    last_run TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS findings_by_subject
    ON findings (repository, subject, status);
CREATE INDEX IF NOT EXISTS findings_by_fingerprint
    ON findings (repository, fingerprint);

-- One row per recorded review, so a review can tell whether it's the first
-- of its subject even when earlier ones found nothing.
CREATE TABLE IF NOT EXISTS reviews (
    run_id TEXT PRIMARY KEY,
    repository TEXT NOT NULL,
    subject TEXT NOT NULL,
    setup TEXT,
    at TEXT NOT NULL
);

-- Every identity decision, for audit and for measuring the matching.
CREATE TABLE IF NOT EXISTS decisions (
    run_id TEXT NOT NULL,
    finding_id INTEGER NOT NULL,
    decision TEXT NOT NULL,
    -- For a possibly dismissed finding, the dismissed one it resembles.
    resembles_id INTEGER,
    -- Where it is in the run's findings, if this run raised it.
    sighting INTEGER,
    at TEXT NOT NULL
);

PRAGMA user_version = {VERSION};
"""

_COLUMNS = "id, subject, fingerprint, status, setup, finding, code, dismissed_as"


class FindingStore:
    def __init__(self, path: Path = DATABASE) -> None:
        self.path = path

    def record(self, run: RunRecord, review: Review) -> Tracking:
        """Matches the review's findings with stored ones, stores the result,
        and logs each decision, all at once."""
        repository = run.repository or LOCAL
        subject = run.source or run.id
        files = [number_lines(f) for f in split_by_file(run.diff or "")]
        setup = review_setup(
            run.model, run.model_digest, run.system_prompt, run.settings_hash
        )
        sightings = [_sighting(repository, f, files) for f in review.findings]
        raised = {id(sighting): i for i, sighting in enumerate(sightings)}
        now = datetime.now(UTC).isoformat()

        with self._connect() as db:
            first = db.execute(
                "SELECT 1 FROM reviews WHERE repository = ? AND subject = ?",
                (repository, subject),
            ).fetchone() is None
            known = _known(db, repository, subject, [s.fingerprint for s in sightings])
            matches = match(
                sightings, known, subject, setup,
                lambda stored: locate(
                    stored.code, stored.finding.file, stored.finding.side, files
                ),
            )
            items = []
            for found in matches:
                item = _apply(db, found, run.id, repository, subject, setup)
                sighting = raised[id(found.sighting)] if found.sighting else None
                resembles = item.resembles.id if item.resembles else None
                db.execute(
                    "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
                    (run.id, item.id, item.decision.value, resembles, sighting, now),
                )
                items.append(item)
            db.execute(
                "INSERT INTO reviews VALUES (?, ?, ?, ?, ?)",
                (run.id, repository, subject, setup, now),
            )
        return Tracking(subject=subject, first=first, items=items)

    def dismiss(self, finding_id: int, reason: DismissReason) -> Stored:
        """Only this finding: another one with the same code and category may
        be a different problem."""
        with self._connect(create=False) as db:
            changed = db.execute(
                "UPDATE findings SET status = ?, dismissed_as = ?, dismissed_at = ? "
                "WHERE id = ?",
                (Status.DISMISSED.value, reason.value,
                 datetime.now(UTC).isoformat(), finding_id),
            ).rowcount
            if not changed:
                raise PRReviewerError(f"There is no finding #{finding_id}.")
            row = db.execute(
                f"SELECT {_COLUMNS} FROM findings WHERE id = ?", (finding_id,)
            ).fetchone()
        return _stored(row)

    def dismissed(self) -> list[Stored]:
        if not self.path.exists():
            return []
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {_COLUMNS} FROM findings WHERE status = ? ORDER BY id",
                (Status.DISMISSED.value,),
            ).fetchall()
        return [_stored(row) for row in rows]

    @contextmanager
    def _connect(self, create: bool = True) -> Iterator[sqlite3.Connection]:
        """One transaction: everything in it is stored, or nothing is."""
        if not create and not self.path.exists():
            raise PRReviewerError("No findings have been stored yet.")
        try:
            private_folder(self.path.parent)
            db = sqlite3.connect(self.path)
        except (OSError, sqlite3.Error) as exc:
            raise PRReviewerError(f"Cannot open {self.path}: {exc}") from exc
        try:
            with db:
                _prepare(db, self.path)
                yield db
        except sqlite3.Error as exc:
            raise PRReviewerError(f"Cannot use {self.path}: {exc}") from exc
        finally:
            db.close()


def _prepare(db: sqlite3.Connection, path: Path) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        db.executescript(_SCHEMA)
    elif version > VERSION:
        raise PRReviewerError(
            f"{path} was made by a newer version of pr-reviewer."
        )


def _sighting(
    repository: str, finding: Finding, files: Sequence[NumberedFile]
) -> Sighting:
    code = code_at(finding, files)
    return Sighting(finding, fingerprint(repository, finding, code), code)


def _known(
    db: sqlite3.Connection, repository: str, subject: str, fingerprints: list[str]
) -> list[Stored]:
    """This subject's open findings, and every finding in the repository
    that shares a fingerprint with one from this review."""
    marks = ", ".join("?" * len(fingerprints))
    rows = db.execute(
        f"SELECT {_COLUMNS} FROM findings WHERE repository = ? AND "
        f"((subject = ? AND status = ?) OR fingerprint IN ({marks})) ORDER BY id",
        (repository, subject, Status.OPEN.value, *fingerprints),
    ).fetchall()
    return [_stored(row) for row in rows]


def _apply(
    db: sqlite3.Connection,
    found: Match,
    run_id: str,
    repository: str,
    subject: str,
    setup: str | None,
) -> Tracked:
    decision, sighting, stored = found.decision, found.sighting, found.stored

    if decision in (Decision.NEW, Decision.POSSIBLY_DISMISSED):
        assert sighting is not None
        cursor = db.execute(
            "INSERT INTO findings (repository, subject, fingerprint, status, setup, "
            "finding, code, first_run, last_run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (repository, subject, sighting.fingerprint, Status.OPEN.value, setup,
             sighting.finding.model_dump_json(), json.dumps(sighting.code),
             run_id, run_id),
        )
        assert cursor.lastrowid is not None
        return Tracked(cursor.lastrowid, decision, sighting.finding, resembles=stored)

    assert stored is not None
    if decision is Decision.HIDDEN:
        assert sighting is not None
        return Tracked(stored.id, decision, sighting.finding)

    if decision in (Decision.STILL_OPEN, Decision.BACK):
        assert sighting is not None
        # The latest wording, because it's what the model says now.
        finding = sighting.finding
        _update(db, stored.id, Status.OPEN, setup, finding.model_dump_json(), run_id)
        return Tracked(stored.id, decision, finding)

    if decision is Decision.KEPT:
        assert found.place is not None
        finding = stored.finding.model_copy(update={
            "side": found.place.side,
            "line_start": found.place.line_start,
            "line_end": found.place.line_end,
        })
        _update(db, stored.id, Status.OPEN, setup, finding.model_dump_json(), run_id)
        return Tracked(stored.id, decision, finding)

    # Gone: kept with its last setup, so it's clear which review raised it.
    _update(db, stored.id, Status.GONE, stored.setup,
            stored.finding.model_dump_json(), run_id)
    return Tracked(stored.id, decision, stored.finding)


def _update(
    db: sqlite3.Connection,
    finding_id: int,
    status: Status,
    setup: str | None,
    finding: str,
    run_id: str,
) -> None:
    db.execute(
        "UPDATE findings SET status = ?, setup = ?, finding = ?, last_run = ? "
        "WHERE id = ?",
        (status.value, setup, finding, run_id, finding_id),
    )


def _stored(row: tuple[object, ...]) -> Stored:
    finding_id, subject, print_, status, setup, finding, code, dismissed_as = row
    assert isinstance(finding_id, int)
    assert isinstance(finding, str) and isinstance(code, str)
    return Stored(
        id=finding_id,
        subject=str(subject),
        fingerprint=str(print_),
        status=Status(status),
        setup=None if setup is None else str(setup),
        finding=Finding.model_validate_json(finding),
        code=tuple(json.loads(code)),
        dismissed_as=None if dismissed_as is None else str(dismissed_as),
    )
