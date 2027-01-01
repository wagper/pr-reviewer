"""Command-line entry point:
`pr-reviewer review-file | review-pr | rerun | dismiss | dismissed`."""

import argparse
import sys
import time
from collections.abc import Mapping
from pathlib import Path

from pydantic import ValidationError

from pr_reviewer.clients.base import ModelClient
from pr_reviewer.clients.ollama import OllamaClient
from pr_reviewer.config import DEFAULT_CONFIG_PATH, Settings, load_settings
from pr_reviewer.errors import PRReviewerError
from pr_reviewer.prompts import SYSTEM_PROMPT
from pr_reviewer.report import print_dismissed, print_review, printable_lines
from pr_reviewer.reviewer import review
from pr_reviewer.runs import RunRecord, load_run, new_run, save_run
from pr_reviewer.schema import DismissReason, Review, Tier
from pr_reviewer.sources.base import DiffSource
from pr_reviewer.sources.github import GitHubPRDiffSource
from pr_reviewer.sources.local import LocalFileDiffSource
from pr_reviewer.sources.recorded import RecordedRunSource
from pr_reviewer.store import FindingStore


def _add_settings_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model", help="model for every tier; overrides the config file"
    )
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

    dismiss_parser = subparsers.add_parser(
        "dismiss", help="Hide a finding while its code stays the same."
    )
    dismiss_parser.add_argument("finding_id", type=int, help="the number after #")
    dismiss_parser.add_argument(
        "--reason", required=True, choices=[r.value for r in DismissReason]
    )

    subparsers.add_parser("dismissed", help="List dismissed findings.")

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    try:
        if args.command == "dismiss":
            _dismiss(args.finding_id, DismissReason(args.reason))
            return
        if args.command == "dismissed":
            print_dismissed(FindingStore().dismissed())
            return

        source: DiffSource
        previous: RunRecord | None = None
        if args.command == "rerun":
            previous = load_run(args.run_file)
            settings = _saved_settings(previous)
            source = RecordedRunSource(previous)
            system_prompt = previous.system_prompt
        else:
            settings = _settings(args)
            if args.command == "review-file":
                source = LocalFileDiffSource(args.diff_file)
            else:
                source = GitHubPRDiffSource(args.pr_url)
            system_prompt = SYSTEM_PROMPT

        run = new_run(
            settings, system_prompt, rerun_of=previous.id if previous else None
        )
        result = _recorded_review(source, _clients(settings), settings, run, previous)
        print_review(result, run.model, FindingStore().record(run, result))
    except PRReviewerError as exc:
        # Messages can quote a server's answer or a path from the diff.
        sys.exit(f"error: {printable_lines(str(exc), '  ')}")


def _dismiss(finding_id: int, reason: DismissReason) -> None:
    FindingStore().dismiss(finding_id, reason)
    print(f"Dismissed #{finding_id} as {reason.value}. Reviews hide it while "
          "its code and category stay the same.")


def _settings(args: argparse.Namespace) -> Settings:
    # --model is for one run, so it replaces the model of every tier.
    return load_settings(args.config, {"model": args.model, "light_model": args.model})


def _clients(settings: Settings) -> dict[Tier, ModelClient]:
    """A client for each tier that sends anything to a model."""
    if settings.model is None:
        raise PRReviewerError(
            "No model is set. Set model in pr-reviewer.toml, or pass --model."
        )
    return {
        Tier.LIGHT: OllamaClient(settings, settings.light_model or settings.model),
        Tier.FULL: OllamaClient(settings, settings.model),
    }


def _recorded_review(
    source: DiffSource,
    clients: Mapping[Tier, ModelClient],
    settings: Settings,
    run: RunRecord,
    previous: RunRecord | None,
) -> Review:
    started = time.monotonic()
    try:
        run.review = review(source, clients, run.system_prompt, run, settings=settings)
        return run.review
    except BaseException as exc:
        run.error = str(exc) or type(exc).__name__
        raise
    finally:
        run.duration_seconds = round(time.monotonic() - started, 3)
        # Checked afterwards because triage picks the model. A skipped review
        # has no model to compare.
        before = previous.model_digest if previous else None
        if before and run.model_digest and before != run.model_digest:
            print("warning: the model has changed since that run.", file=sys.stderr)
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
