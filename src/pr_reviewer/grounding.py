"""Drops findings about code the model was never shown. ADR-0002 §5.6."""

from pr_reviewer.diff import NumberedFile, ShownLines
from pr_reviewer.schema import Finding, Side


def split_grounded(
    findings: list[Finding], shown: list[NumberedFile]
) -> tuple[list[Finding], list[Finding]]:
    """Returns (grounded, rejected). A finding whose lines exist only on the
    other side of the diff is kept with its side corrected: small models often
    mislabel the side of lines they cite correctly."""
    by_path: dict[str, ShownLines] = {}
    for file in shown:
        seen = by_path.get(file.path, ShownLines(frozenset(), frozenset()))
        by_path[file.path] = ShownLines(
            seen.old | file.lines.old, seen.new | file.lines.new
        )

    grounded: list[Finding] = []
    rejected: list[Finding] = []
    for finding in findings:
        side = _grounded_side(finding, by_path)
        if side is None:
            rejected.append(finding)
        else:
            grounded.append(finding.model_copy(update={"side": side}))
    return grounded, rejected


def _grounded_side(finding: Finding, by_path: dict[str, ShownLines]) -> Side | None:
    lines = by_path.get(finding.file)
    if lines is None and finding.file[:2] in ("a/", "b/"):
        lines = by_path.get(finding.file[2:])
    if lines is None:
        return None

    other = Side.NEW if finding.side is Side.OLD else Side.OLD
    for side in (finding.side, other):
        if _covers(lines.old if side is Side.OLD else lines.new, finding):
            return side
    return None


def _covers(shown: frozenset[int], finding: Finding) -> bool:
    start, end = finding.line_start, finding.line_end
    if start > end or end - start >= len(shown):
        return False
    return all(line in shown for line in range(start, end + 1))
