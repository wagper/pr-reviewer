from pr_reviewer.schema import Review, Side, Triage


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
            print(f"  {path}")
        print()

    if review.skipped_files:
        print(f"PARTIAL REVIEW: {reviewed} of {total} files reviewed. "
              "Too large for the model:")
        for path in review.skipped_files:
            print(f"  {path}")
        print()

    if not review.reviewed_files:
        print("Nothing was reviewed.")
        return

    if not review.findings:
        print(f"No findings. Files reviewed: {reviewed} of {total}.")

    for finding in review.findings:
        old = " (old version)" if finding.side is Side.OLD else ""
        print(f"[{finding.severity.value}/{finding.category.value}] "
              f"{finding.file}:{finding.line_start}-{finding.line_end}{old} "
              f"(confidence {finding.confidence:.2f})")
        print(f"  {finding.evidence}")
        if finding.suggested_fix:
            print(f"  fix: {finding.suggested_fix}")

    if review.rejected_findings:
        count = len(review.rejected_findings)
        print(f"\nRejected {count} finding{'s' if count != 1 else ''} about lines "
              "the model wasn't shown.")


def _print_triage(triage: Triage, model: str | None) -> None:
    by = f", reviewed by {model}" if model else ""
    print(f"Tier: {triage.tier.value}{by}")
    for reason in triage.reasons:
        print(f"  {reason}")
    print()
