from pr_reviewer.schema import Review


def print_review(review: Review) -> None:
    reviewed = len(review.reviewed_files)
    total = reviewed + len(review.skipped_files)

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
        return

    for finding in review.findings:
        print(f"[{finding.severity.value}/{finding.category.value}] "
              f"{finding.file}:{finding.line_start}-{finding.line_end} "
              f"(confidence {finding.confidence:.2f})")
        print(f"  {finding.evidence}")
        if finding.suggested_fix:
            print(f"  fix: {finding.suggested_fix}")
