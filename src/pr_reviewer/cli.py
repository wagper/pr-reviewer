"""Command-line entry point: `pr-reviewer review-file | review-pr | rerun`."""

import argparse
import sys
import time
from pathlib import Path

from pydantic import ValidationError

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.clients.ollama import OllamaClient
from pr_reviewer.config import DEFAULT_CONFIG_PATH, Settings, load_settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.prompts import SYSTEM_PROMPT
from pr_reviewer.report import print_review
from pr_reviewer.reviewer import review
from pr_reviewer.runs import RunRecord, load_run, new_run, save_run
from pr_reviewer.schema import Review
from pr_reviewer.sources.base import DiffSource
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource
from pr_reviewer.sources.recorded import RecordedRunSource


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
        "review-pr", help="Review a GitHub PR (read-only)."
    )
    review_pr_parser.add_argument(
        "pr_url", help="e.g. https://github.com/owner/repo/pull/123"
    )
    _add_settings_args(review_pr_parser)

    rerun_parser = subparsers.add_parser(
        "rerun", help="Repeat a saved run with its own diff, prompt, and settings."
    )
    rerun_parser.add_argument("run_file", type=Path, help="e.g. runs/<id>.json")

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    try:
        source: DiffSource
        previous: RunRecord | None = None
        if args.command == "rerun":
            previous = load_run(args.run_file)
            settings = _saved_settings(previous)
            source = RecordedRunSource(previous)
            system_prompt = previous.system_prompt
        else:
            settings = load_settings(args.config, {"model": args.model})
            if args.command == "review-file":
                source = LocalFileDiffSource(args.diff_file)
            else:
                source = GitHubPRDiffSource(args.pr_url)
            system_prompt = SYSTEM_PROMPT

        run = new_run(
            settings, system_prompt, rerun_of=previous.id if previous else None
        )
        print_review(_recorded_review(source, OllamaClient(settings), run, previous))
    except PRReviewerError as exc:
        sys.exit(f"error: {exc}")


def _recorded_review(
    source: DiffSource,
    client: ModelClient,
    run: RunRecord,
    previous: RunRecord | None,
) -> Review:
    started = time.monotonic()
    try:
        run.model_digest = client.model_digest()
        if previous and previous.model_digest != run.model_digest:
            print("warning: the model has changed since that run.", file=sys.stderr)
        run.review = review(source, client, run.system_prompt, run)
        return run.review
    except BaseException as exc:
        run.error = str(exc) or type(exc).__name__
        raise
    finally:
        run.duration_seconds = round(time.monotonic() - started, 3)
        print(f"Saved run: {save_run(run)}", file=sys.stderr)


def _saved_settings(run: RunRecord) -> Settings:
    try:
        return Settings.model_validate(run.settings)
    except ValidationError as exc:
        raise PRReviewerError(
            f"Run {run.id} used settings this version doesn't support."
        ) from exc


if __name__ == "__main__":
    main()
