"""Step-1 skeleton: feed a diff to a local model, get structured findings back.

Usage: uv run scripts/review.py <diff-file> [--model gemma3]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_reviewer.model_client import OllamaClient  # noqa: E402

SYSTEM_PROMPT = """\
You are a code reviewer. You will be given a unified diff. Identify concrete
defects only: correctness bugs, security issues, performance problems, or
missing test coverage for changed behavior. Do not comment on style unless
asked. For each finding, cite the file and line range from the diff and give
concrete evidence for why it is a defect. If you find nothing, return an
empty findings list rather than inventing an issue."""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("diff_file", type=Path)
    parser.add_argument("--model", default="gemma3")
    args = parser.parse_args()

    diff = args.diff_file.read_text()
    client = OllamaClient(model=args.model)
    result = client.review(SYSTEM_PROMPT, diff)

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


if __name__ == "__main__":
    main()
