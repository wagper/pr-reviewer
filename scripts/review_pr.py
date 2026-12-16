"""Step-1c skeleton: fetch a GitHub PR's diff and review it with a local model.

Read-only: fetches the diff via GitHub's public .diff endpoint and only
prints results locally. Nothing is posted back to GitHub.

Works for public repos without authentication. Set GITHUB_TOKEN to raise
the rate limit or to access a private repo you have access to.

Usage: uv run scripts/review_pr.py <pr-url> [--model gemma3]
"""

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import httpx  # noqa: E402

from pr_reviewer.model_client import OllamaClient  # noqa: E402
from pr_reviewer.prompts import SYSTEM_PROMPT  # noqa: E402
from pr_reviewer.report import print_findings  # noqa: E402

PR_URL_RE = re.compile(
    r"github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<number>\d+)"
)

# Keeps a noisy small local model from choking on huge diffs. Real sizing
# (hierarchical review per ADR-0002 §5.8) comes later.
MAX_DIFF_CHARS = 60_000


def fetch_diff(owner: str, repo: str, number: str) -> str:
    url = f"https://github.com/{owner}/{repo}/pull/{number}.diff"
    headers = {}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = httpx.get(url, headers=headers, follow_redirects=True, timeout=30.0)
    response.raise_for_status()
    return response.text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pr_url", help="e.g. https://github.com/owner/repo/pull/123")
    parser.add_argument("--model", default="gemma3")
    args = parser.parse_args()

    match = PR_URL_RE.search(args.pr_url)
    if not match:
        sys.exit(f"Could not parse a GitHub PR URL from: {args.pr_url}")

    diff = fetch_diff(match["owner"], match["repo"], match["number"])
    if len(diff) > MAX_DIFF_CHARS:
        print(f"Diff is {len(diff)} chars, truncating to {MAX_DIFF_CHARS}.",
              file=sys.stderr)
        diff = diff[:MAX_DIFF_CHARS]

    client = OllamaClient(model=args.model)
    result = client.review(SYSTEM_PROMPT, diff)
    print_findings(result)


if __name__ == "__main__":
    main()
