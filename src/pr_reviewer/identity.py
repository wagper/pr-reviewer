"""Recognises the same finding across reviews. ADR-0002 §5.7.

A finding is identified by what it points at, never by how the model put
it: the repository, the file, and the code, with blank lines and spacing
normalised away. Line numbers move when code above changes, and the model
rewords its findings and changes their category between runs."""

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from pr_reviewer.diff import NumberedFile
from pr_reviewer.schema import Finding, Side

# A finding's code, one entry per non-blank line.
Code = tuple[str, ...]


class Status(str, Enum):
    OPEN = "open"
    GONE = "gone"
    DISMISSED = "dismissed"


class Decision(str, Enum):
    """What matching decided about one finding. Every decision is logged."""

    NEW = "new"
    # Raised again after it was gone.
    BACK = "back"
    STILL_OPEN = "still open"
    # Not raised this time, but its code and the review's setup are unchanged.
    KEPT = "kept"
    # Same code and category as a dismissed finding, so not shown.
    HIDDEN = "hidden"
    # Same code as a dismissed finding, but another category, or that one was
    # already matched: shown, because it may be a different problem.
    POSSIBLY_DISMISSED = "possibly dismissed before"
    GONE_CODE = "gone, code changed"
    GONE_SETUP = "gone, setup changed"
    # The model didn't say which version it is, so it may not be the one that
    # raised the finding.
    GONE_UNVERSIONED = "gone, model version unknown"


@dataclass(frozen=True)
class Place:
    """Where a finding's code is in a diff."""

    side: Side
    line_start: int
    line_end: int


@dataclass(frozen=True)
class Sighting:
    """A finding from this review, with what identifies it."""

    finding: Finding
    fingerprint: str
    code: Code


@dataclass(frozen=True)
class Stored:
    id: int
    # What was reviewed: a pull request, or a diff file.
    subject: str
    fingerprint: str
    status: Status
    # The setup of the review that last raised or kept it; None if unknown.
    setup: str | None
    finding: Finding
    code: Code
    dismissed_as: str | None = None


@dataclass(frozen=True)
class Match:
    decision: Decision
    # This review's finding; None when a stored one is kept or gone.
    sighting: Sighting | None = None
    # The stored finding it matched, or for POSSIBLY_DISMISSED the dismissed
    # one it resembles; None when it's new.
    stored: Stored | None = None
    # Where a kept finding's code is now.
    place: Place | None = None


def normalised(lines: Iterable[str]) -> Code:
    """Drops blank lines and collapses spacing, so re-indenting the code or
    inserting blank lines doesn't change what a finding points at."""
    return tuple(" ".join(line.split()) for line in lines if line.strip())


def code_at(finding: Finding, files: Sequence[NumberedFile]) -> Code:
    """The normalised code a grounded finding points at."""
    lines = _code_by_line(files, finding.file, finding.side)
    span = range(finding.line_start, finding.line_end + 1)
    return normalised(lines.get(number, "") for number in span)


def fingerprint(repository: str, finding: Finding, code: Code) -> str:
    """The anchor is the file and its code, and the evidence hash covers the
    same code, so one hash serves both (ADR-0002 §5.7). The side is left out
    like the line numbers: unchanged lines are on both sides, and the model
    cites either."""
    key = [repository, finding.file, list(code)]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def review_setup(
    model: str | None, digest: str | None, prompt: str, settings_hash: str
) -> str | None:
    """What has to stay the same for a finding to stay open without being
    raised again: the model, its version, the prompt, and the settings. None
    when a model was used but didn't say which version it is. No model, for a
    skipped review, is a setup of its own."""
    if model is not None and digest is None:
        return None
    prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()
    key = [model, digest, prompt_hash, settings_hash]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def locate(
    code: Code, path: str, side: Side, files: Sequence[NumberedFile]
) -> Place | None:
    """Where the code is in this diff, looking on `side` first, or None if the
    diff doesn't show it. Blank lines inside it don't matter; lines the diff
    leaves out do, because the model can't have seen the code whole."""
    if not code:
        return None
    other = Side.NEW if side is Side.OLD else Side.OLD
    for where in (side, other):
        lines = _code_by_line(files, path, where)
        for block in _consecutive(sorted(lines)):
            shown = [n for n in block if lines[n].strip()]
            texts = normalised(lines[n] for n in shown)
            for start in range(len(texts) - len(code) + 1):
                if texts[start : start + len(code)] == code:
                    return Place(where, shown[start], shown[start + len(code) - 1])
    return None


def match(
    sightings: Sequence[Sighting],
    known: Sequence[Stored],
    subject: str,
    setup: str | None,
    where: Callable[[Stored], Place | None],
) -> list[Match]:
    """Matches this review's findings with stored ones, then decides what
    happens to this subject's open findings that weren't raised again.

    `known` holds this subject's open findings, and every stored finding in
    the repository that shares a fingerprint with a sighting. `where` finds a
    stored finding's code in this review's diff.

    A sighting is a stored finding only if the category matches too: the same
    code can have more than one problem. Each stored finding matches at most
    one sighting. Both rules show a duplicate when the model changes a
    category, which the ADR prefers to hiding a real problem."""
    used: set[int] = set()
    matches: list[Match] = []
    for sighting in sightings:
        same_code = [k for k in known if k.fingerprint == sighting.fingerprint]
        free = [
            k for k in same_code
            if k.id not in used and k.finding.category is sighting.finding.category
        ]
        # A finding dismissed in another pull request stays dismissed: the
        # code, and so the finding, is the same.
        stored = (
            _first(free, Status.DISMISSED, subject)
            or _first(free, Status.OPEN, subject)
            or _first(free, Status.GONE, subject)
            or _first(free, Status.DISMISSED)
        )
        if stored is not None:
            used.add(stored.id)
            matches.append(Match(_AGAIN[stored.status], sighting, stored))
        elif dismissed := _first(same_code, Status.DISMISSED):
            matches.append(Match(Decision.POSSIBLY_DISMISSED, sighting, dismissed))
        else:
            matches.append(Match(Decision.NEW, sighting))

    for stored in known:
        if stored.subject != subject or stored.status is not Status.OPEN:
            continue
        if stored.id in used:
            continue
        place = where(stored)
        if place is None:
            matches.append(Match(Decision.GONE_CODE, stored=stored))
        elif setup is None:
            matches.append(Match(Decision.GONE_UNVERSIONED, stored=stored))
        elif stored.setup != setup:
            # Another model or prompt may not agree, so it has to raise the
            # finding itself (ADR-0002 §5.7).
            matches.append(Match(Decision.GONE_SETUP, stored=stored))
        else:
            matches.append(Match(Decision.KEPT, stored=stored, place=place))
    return matches


@dataclass(frozen=True)
class Tracked:
    """A finding as a review reports it, with its stored ID."""

    id: int
    decision: Decision
    finding: Finding
    # For POSSIBLY_DISMISSED, the dismissed finding it resembles.
    resembles: Stored | None = None


@dataclass(frozen=True)
class Tracking:
    """How a review compares with the last review of the same subject."""

    subject: str
    first: bool
    items: list[Tracked]


_AGAIN = {
    Status.DISMISSED: Decision.HIDDEN,
    Status.OPEN: Decision.STILL_OPEN,
    Status.GONE: Decision.BACK,
}


def _first(
    stored: Iterable[Stored], status: Status, subject: str | None = None
) -> Stored | None:
    for candidate in stored:
        if candidate.status is status and subject in (None, candidate.subject):
            return candidate
    return None


def _code_by_line(
    files: Sequence[NumberedFile], path: str, side: Side
) -> dict[int, str]:
    # A file can appear more than once in a diff.
    lines: dict[int, str] = {}
    for file in files:
        if file.path == path:
            lines.update(file.old_code if side is Side.OLD else file.new_code)
    return lines


def _consecutive(numbers: list[int]) -> list[list[int]]:
    blocks: list[list[int]] = []
    for number in numbers:
        if blocks and number == blocks[-1][-1] + 1:
            blocks[-1].append(number)
        else:
            blocks.append([number])
    return blocks
