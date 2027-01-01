import unicodedata
from collections import Counter

from pr_reviewer.identity import Decision, Stored, Tracked, Tracking
from pr_reviewer.schema import Finding, Review, Side, Triage

# Characters that a terminal acts on or that don't show: controls, invisible
# formatting such as right-to-left overrides, and line separators.
HIDDEN = ("Cc", "Cf", "Zl", "Zp")


def print_review(
    review: Review, model: str | None, tracking: Tracking
) -> None:
    """Prints the tier, what was and wasn't covered, how this review compares
    with the last one, then the findings. `model` is the one that reviewed
    it, if any did."""
    if review.triage:
        _print_triage(review.triage, model)

    reviewed = len(review.reviewed_files)
    # A file can be both reviewed and skipped, when a line of it is too long.
    total = len(
        {*review.reviewed_files, *review.skipped_files, *review.generated_files}
    )

    if review.generated_files:
        print("Not reviewed, because they are generated files or lockfiles:")
        for path in review.generated_files:
            print(f"  {printable(path)}")
        print()

    if review.skipped_files:
        print("PARTIAL REVIEW. Parts too large for the model were left out of:")
        for path in review.skipped_files:
            print(f"  {printable(path)}")
        print()

    # Said every time, because silence reads as approval (ADR-0002 §2, §7).
    if review.reviewed_files:
        # Each pass sees only its part, so a problem across parts can be missed.
        passes = (
            f", in {review.passes} passes that each saw part of the diff"
            if review.passes > 1 else ""
        )
        print(
            f"Reviewed {reviewed} of {total} file{'s' if total != 1 else ''}"
            f"{passes}. The model saw only the diff, not the rest of each file."
        )
    else:
        print("Nothing was reviewed.")

    shown = [item for item in tracking.items if item.decision in _LABELS]
    gone = [item for item in tracking.items if item.decision in _GONE]
    hidden = sum(item.decision is Decision.HIDDEN for item in tracking.items)
    print(_comparison(tracking))
    if review.reviewed_files and not (shown or hidden):
        print("No findings.")

    for item in shown:
        finding = item.finding
        print(f"\n#{item.id} {_label(item)} {_where(finding)} "
              f"(confidence {finding.confidence:.2f})")
        print(f"  {printable_lines(finding.evidence, '  ')}")
        if finding.suggested_fix:
            print(f"  fix: {printable_lines(finding.suggested_fix, '  ')}")

    if gone:
        print("\nGone since the last review:")
        for item in gone:
            print(f"  #{item.id} {_where(item.finding)}: {_GONE[item.decision]}.")

    if shown or gone:
        print("\nSeverity and confidence are the model's own guesses, not calibrated.")

    # Said every time: a new problem on the same code and with the same
    # category as a dismissed finding is hidden with it.
    print(f"\n{hidden} finding{'s' if hidden != 1 else ''} hidden because "
          "dismissed before. List them with: pr-reviewer dismissed")

    if review.rejected_findings:
        count = len(review.rejected_findings)
        print(f"\nRejected {count} finding{'s' if count != 1 else ''} about lines "
              "the model wasn't shown.")


def print_dismissed(findings: list[Stored]) -> None:
    if not findings:
        print("No dismissed findings.")
    for stored in findings:
        print(f"#{stored.id} ({stored.dismissed_as}) {_where(stored.finding)}")
        print(f"  in {printable(stored.subject)}")
        print(f"  {printable_lines(stored.finding.evidence, '  ')}")


_LABELS = {
    Decision.NEW: "new",
    Decision.POSSIBLY_DISMISSED: "new",
    Decision.BACK: "back after it was gone",
    Decision.STILL_OPEN: "still open",
    Decision.KEPT: "still open, not raised this time",
}

_GONE = {
    Decision.GONE_CODE: "its code changed or is no longer in the diff",
    Decision.GONE_SETUP: (
        "the model, prompt, or settings changed, and this review didn't raise it"
    ),
    Decision.GONE_UNVERSIONED: (
        "the model didn't say which version it is, and this review didn't raise it"
    ),
}


def _label(item: Tracked) -> str:
    dismissed = item.resembles
    if item.decision is Decision.POSSIBLY_DISMISSED and dismissed:
        return (f"new, possibly dismissed before as #{dismissed.id} "
                f"({dismissed.dismissed_as})")
    return _LABELS[item.decision]


def _comparison(tracking: Tracking) -> str:
    subject = printable(tracking.subject)
    if tracking.first:
        return f"First review of {subject}."
    counts = Counter(item.decision for item in tracking.items)
    new = counts[Decision.NEW] + counts[Decision.POSSIBLY_DISMISSED]
    still = counts[Decision.STILL_OPEN] + counts[Decision.KEPT]
    gone = sum(counts[decision] for decision in _GONE)
    back = f"{counts[Decision.BACK]} back, " if counts[Decision.BACK] else ""
    return (f"Compared with the last review of {subject}: "
            f"{new} new, {back}{still} still open, {gone} gone.")


def _where(finding: Finding) -> str:
    old = " (old version)" if finding.side is Side.OLD else ""
    return (f"[{finding.severity.value}/{finding.category.value}] "
            f"{printable(finding.file)}:{finding.line_start}-{finding.line_end}{old}")


def printable(text: str) -> str:
    """Text from a diff, a model, or a server, on one line, with hidden
    characters shown as escapes. Printed as they are, they could move the
    cursor, rewrite what was printed, or change how it reads. ADR-0002 §9
    asks this of posted comments; a terminal needs it too."""
    return "".join(_escaped(char) for char in text)


def printable_lines(text: str, indent: str) -> str:
    """Like printable, but keeps line breaks and indents every new line, so
    the text can't pass for the tool's own output."""
    return f"\n{indent}".join(printable(line) for line in text.split("\n"))


def _escaped(char: str) -> str:
    if char == "\t" or unicodedata.category(char) not in HIDDEN:
        return char
    code = ord(char)
    if code < 0x100:
        return f"\\x{code:02x}"
    if code < 0x10000:
        return f"\\u{code:04x}"
    return f"\\U{code:08x}"


def _print_triage(triage: Triage, model: str | None) -> None:
    by = f", reviewed by {printable(model)}" if model else ""
    print(f"Tier: {triage.tier.value}{by}")
    for reason in triage.reasons:
        print(f"  {printable(reason)}")
    print()
