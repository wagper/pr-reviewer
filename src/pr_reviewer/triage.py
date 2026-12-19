"""Decides how much review a diff gets, from what its files are and how much
code changed. ADR-0002 §5.2. Rules only: the small model that scores risk
waits until step 6 can set its thresholds.

Which paths belong to which class comes from the settings, so nothing here
depends on a repository's language. Triage is biased toward reviewing too
much, because sending a dangerous change to a cheap review costs far more
than over-reviewing a routine one."""

from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase

from pr_reviewer.config import Settings
from pr_reviewer.diff import WHOLE_DIFF, NumberedFile
from pr_reviewer.schema import FileClass, Tier, Triage

LABELS = {
    FileClass.HIGH_RISK: "high-risk",
    FileClass.INSTRUCTIONS_AND_AUTOMATION: "instructions and automation",
    FileClass.DECISION_DOCUMENT: "decision documents",
}

# The classes that lower a file's review. Their patterns match the file
# itself, and match a folder's contents only when they end in "/", so a
# folder named notes.md/ can't turn the code in it into a document.
LESS_REVIEW = (FileClass.DOCUMENT, FileClass.GENERATED)


def triage(files: Sequence[NumberedFile], settings: Settings) -> Triage:
    """Picks a tier from each file's class and how much code changed.

    One file that needs a full review is enough to give the whole diff one.
    A file of an unknown kind counts as code, and a tie goes to the higher
    tier."""
    limit = settings.full_review_lines
    classes: dict[str, FileClass] = {}
    for file in files:
        # A renamed file is judged by both names, so moving code out of a
        # high-risk folder doesn't lower its review.
        names = [file.path, file.old_path] if file.old_path else [file.path]
        found = [classify(name, settings) for name in names]
        if file.path in classes:
            found.append(classes[file.path])
        classes[file.path] = strictest(found)

    reasons = []
    for file_class, label in LABELS.items():
        paths = [path for path, its_class in classes.items() if its_class is file_class]
        if paths:
            reasons.append(f"{label}: {_some(paths)}")
    if any(file.path == WHOLE_DIFF for file in files):
        reasons.append("the diff doesn't name its files, so any could be high-risk")
    code_lines = sum(f.changed for f in files if classes[f.path] is FileClass.CODE)
    if code_lines >= limit:
        reasons.append(
            f"{code_lines} changed lines of code; {limit} or more get a full review"
        )
    if reasons:
        return Triage(tier=Tier.FULL, reasons=reasons, classes=classes)

    if FileClass.CODE in classes.values():
        reason = (
            f"{code_lines} changed lines of code; "
            f"fewer than {limit} get a light review"
        )
        return Triage(tier=Tier.LIGHT, reasons=[reason], classes=classes)
    if FileClass.DOCUMENT in classes.values():
        others = " and generated files" if FileClass.GENERATED in classes.values() else ""
        reason = f"only documents{others} changed"
        return Triage(tier=Tier.LIGHT, reasons=[reason], classes=classes)
    reason = "only generated files and lockfiles changed"
    return Triage(tier=Tier.SKIP, reasons=[reason], classes=classes)


def classify(path: str, settings: Settings) -> FileClass:
    """The strictest class the path fits, or code if it fits none, so a file
    of an unknown kind is still reviewed."""
    if path == WHOLE_DIFF:
        # It could be any file, so no pattern may lower its review.
        return FileClass.CODE
    lists = [
        (FileClass.HIGH_RISK, settings.high_risk_paths),
        (FileClass.INSTRUCTIONS_AND_AUTOMATION, settings.automation_paths),
        (FileClass.DECISION_DOCUMENT, settings.decision_paths),
        (FileClass.DOCUMENT, settings.document_paths),
        (FileClass.GENERATED, settings.generated_paths),
    ]
    for file_class, patterns in lists:
        folders = file_class not in LESS_REVIEW
        if any(matches(path, pattern, folders=folders) for pattern in patterns):
            return file_class
    return FileClass.CODE


def strictest(classes: Iterable[FileClass]) -> FileClass:
    order = list(FileClass)
    return min(classes, key=order.index)


def next_to_drop(
    files: Sequence[NumberedFile], classes: dict[str, FileClass]
) -> NumberedFile:
    """The file to leave out when the diff doesn't fit: the least strict
    class first, and the largest within it, which keeps the most files."""
    order = list(FileClass)
    return max(files, key=lambda f: (order.index(classes[f.path]), len(f.text)))


def matches(path: str, pattern: str, *, folders: bool = True) -> bool:
    """Reads the pattern like a line of .gitignore, ignoring case:

    - With no "/" except at the end, it matches a name at any depth.
      Otherwise it matches from the root of the repository.
    - "*" and "?" match within one name, and "**" any number of folders.
    - Ending in "/", it matches only folders.
    - A matching folder covers everything in it.

    With folders=False, a pattern that doesn't end in "/" matches only the
    file itself. There are no exceptions with "!"."""
    parts = path.lower().split("/")
    pattern = pattern.lower()
    only_folders = pattern.endswith("/")
    body = pattern.rstrip("/")
    segments = body.lstrip("/").split("/")
    if "/" not in body:
        segments = ["**", *segments]
    # How many leading names to compare: fewer than all is a folder above
    # the file, and all of them is the file.
    if only_folders:
        lengths = range(1, len(parts))
    elif folders:
        lengths = range(1, len(parts) + 1)
    else:
        lengths = range(len(parts), len(parts) + 1)
    return any(_fits(segments, parts[:length]) for length in lengths)


def _fits(segments: list[str], names: list[str]) -> bool:
    if not segments:
        return not names
    first, rest = segments[0], segments[1:]
    if first == "**":
        # At the end, "**" needs at least one name: "a/**" is what's inside
        # a, not a itself.
        fewest = 0 if rest else 1
        return any(_fits(rest, names[i:]) for i in range(fewest, len(names) + 1))
    return bool(names) and fnmatchcase(names[0], first) and _fits(rest, names[1:])


def _some(paths: list[str], limit: int = 5) -> str:
    shown = ", ".join(paths[:limit])
    return shown if len(paths) <= limit else f"{shown}, and {len(paths) - limit} more"
