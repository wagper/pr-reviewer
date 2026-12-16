from pr_reviewer.schema import ReviewResult


def print_findings(result: ReviewResult) -> None:
    if not result.findings:
        print("No findings.")
        return

    for finding in result.findings:
        print(f"[{finding.severity.value}/{finding.category.value}] "
              f"{finding.file}:{finding.line_start}-{finding.line_end} "
              f"(confidence {finding.confidence:.2f})")
        print(f"  {finding.evidence}")
        if finding.suggested_fix:
            print(f"  fix: {finding.suggested_fix}")
