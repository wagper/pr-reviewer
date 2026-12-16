"""Step-1 skeleton: feed a diff to a local model, get structured findings back.

Usage: uv run scripts/review.py <diff-file> [--model gemma3]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_reviewer.model_client import OllamaClient  # noqa: E402
from pr_reviewer.prompts import SYSTEM_PROMPT  # noqa: E402
from pr_reviewer.report import print_findings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("diff_file", type=Path)
    parser.add_argument("--model", default="gemma3")
    args = parser.parse_args()

    diff = args.diff_file.read_text()
    client = OllamaClient(model=args.model)
    result = client.review(SYSTEM_PROMPT, diff)
    print_findings(result)


if __name__ == "__main__":
    main()
