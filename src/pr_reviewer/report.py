import unicodedata

from pr_reviewer.schema import Review, Side, Triage

# Characters that a terminal acts on or that don't show: controls, invisible
# formatting such as right-to-left overrides, and line separators.
HIDDEN = ("Cc", "Cf", "Zl", "Zp")


def print_review(review: Review, model: str | None = None) -> None:
    """Prints the tier, what was and wasn't covered, then the findings.
    `model` is the one that reviewed it, if any did."""
    if review.triage:
        _print_triage(review.triage, model)

    reviewed = len(review.reviewed_files)
    total = reviewed + len(review.skipped_files) + len(review.generated_files)

    if review.generated_files:
        print("Not reviewed, because they are generated files or lockfiles:")
        for path in review.generated_files:
            print(f"  {printable(path)}")
        print()

    if review.skipped_files:
        print("PARTIAL REVIEW. Too large for the model:")
        for path in review.skipped_files:
            print(f"  {printable(path)}")
        print()

    if not review.reviewed_files:
        print("Nothing was reviewed.")
        return

    # Said every time, because silence reads as approval (ADR-0002 §2, §7).
    print(
        f"Reviewed {reviewed} of {total} file{'s' if total != 1 else ''}. "
        "The model saw only the diff, not the rest of each file."
    )
    if not review.findings:
        print("No findings.")

    for finding in review.findings:
        old = " (old version)" if finding.side is Side.OLD else ""
        print(f"\n[{finding.severity.value}/{finding.category.value}] "
              f"{printable(finding.file)}:{finding.line_start}-{finding.line_end}"
              f"{old} (confidence {finding.confidence:.2f})")
        print(f"  {printable_lines(finding.evidence, '  ')}")
        if finding.suggested_fix:
            print(f"  fix: {printable_lines(finding.suggested_fix, '  ')}")
    if review.findings:
        print("\nSeverity and confidence are the model's own guesses, not calibrated.")

    if review.rejected_findings:
        count = len(review.rejected_findings)
        print(f"\nRejected {count} finding{'s' if count != 1 else ''} about lines "
              "the model wasn't shown.")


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
