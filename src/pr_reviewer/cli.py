"""Command-line entry point: `pr-reviewer review-file ...` / `review-pr ...`."""

import argparse
import sys
from pathlib import Path

from pr_reviewer.clients.ollama import OllamaClient
from pr_reviewer.report import print_findings
from pr_reviewer.reviewer import review_diff
from pr_reviewer.sources.github import InvalidPRUrlError, fetch_pr_diff
from pr_reviewer.sources.local import read_diff


def _add_model_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default="gemma3")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pr-reviewer")
    subparsers = parser.add_subparsers(dest="command", required=True)

    review_file_parser = subparsers.add_parser(
        "review-file", help="Review a local diff file."
    )
    review_file_parser.add_argument("diff_file", type=Path)
    _add_model_arg(review_file_parser)

    review_pr_parser = subparsers.add_parser(
        "review-pr", help="Review a public GitHub PR (read-only, fetches .diff)."
    )
    review_pr_parser.add_argument(
        "pr_url", help="e.g. https://github.com/owner/repo/pull/123"
    )
    _add_model_arg(review_pr_parser)

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    if args.command == "review-file":
        diff = read_diff(args.diff_file)
    else:
        try:
            diff = fetch_pr_diff(args.pr_url)
        except InvalidPRUrlError as exc:
            sys.exit(str(exc))

    client = OllamaClient(model=args.model)
    result = review_diff(client, diff)
    print_findings(result)


if __name__ == "__main__":
    main()
