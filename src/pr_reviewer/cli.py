"""Command-line entry point: `pr-reviewer review-file ...` / `review-pr ...`."""

import argparse
import sys
from pathlib import Path

from pr_reviewer.clients.ollama import OllamaClient
from pr_reviewer.config import DEFAULT_CONFIG_PATH, load_settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.report import print_review
from pr_reviewer.reviewer import review
from pr_reviewer.sources.base import DiffSource
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource


def _add_settings_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", help="Ollama model; overrides the config file")
    parser.add_argument(
        "--config",
        type=Path,
        help=f"config file (default: {DEFAULT_CONFIG_PATH}, if it exists)",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pr-reviewer")
    subparsers = parser.add_subparsers(dest="command", required=True)

    review_file_parser = subparsers.add_parser(
        "review-file", help="Review a local diff file."
    )
    review_file_parser.add_argument("diff_file", type=Path)
    _add_settings_args(review_file_parser)

    review_pr_parser = subparsers.add_parser(
        "review-pr", help="Review a public GitHub PR (read-only, fetches .diff)."
    )
    review_pr_parser.add_argument(
        "pr_url", help="e.g. https://github.com/owner/repo/pull/123"
    )
    _add_settings_args(review_pr_parser)

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    try:
        settings = load_settings(args.config, {"model": args.model})
        source: DiffSource
        if args.command == "review-file":
            source = LocalFileDiffSource(args.diff_file)
        else:
            source = GitHubPRDiffSource(args.pr_url)
        print_review(review(source, OllamaClient(settings)))
    except PRReviewerError as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
